from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from .models import Folder
from .views import FolderViewSet


class FolderSequenceOrderingTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.user = get_user_model().objects.create_user(
            username="dms-seq-user",
            password="testpass123",
        )

    def _call_view(self, view, request, **kwargs):
        force_authenticate(request, user=self.user)
        response = view(request, **kwargs)
        response.render()
        return response

    def test_folder_create_accepts_sequence_no(self):
        view = FolderViewSet.as_view({"post": "create"})
        request = self.factory.post(
            "/dms/folders/",
            {
                "name": "Sequenced Root",
                "parent": None,
                "sequence_no": 7,
                "folder_kind": "generic",
                "can_upload_files": False,
            },
            format="json",
        )

        response = self._call_view(view, request)

        self.assertEqual(response.status_code, 201)
        created = Folder.objects.get(name="Sequenced Root", created_by=self.user)
        self.assertEqual(created.sequence_no, 7)
        self.assertEqual(response.data["sequence_no"], 7)

    def test_root_folder_list_orders_by_sequence_then_name(self):
        Folder.objects.create(created_by=self.user, name="Zulu", sequence_no=2)
        Folder.objects.create(created_by=self.user, name="Alpha", sequence_no=1)
        Folder.objects.create(created_by=self.user, name="Bravo", sequence_no=1)

        view = FolderViewSet.as_view({"get": "list"})
        request = self.factory.get("/dms/folders/")
        response = self._call_view(view, request)

        self.assertEqual(response.status_code, 200)
        names = [row["name"] for row in response.data]
        self.assertEqual(names, ["References", "Alpha", "Bravo", "Zulu"])

    def test_folder_retrieve_orders_children_by_sequence_then_name(self):
        parent = Folder.objects.create(created_by=self.user, name="Parent", sequence_no=5)
        Folder.objects.create(created_by=self.user, name="Zulu Child", parent=parent, sequence_no=2)
        Folder.objects.create(created_by=self.user, name="Alpha Child", parent=parent, sequence_no=1)
        Folder.objects.create(created_by=self.user, name="Bravo Child", parent=parent, sequence_no=1)

        view = FolderViewSet.as_view({"get": "retrieve"})
        request = self.factory.get(f"/dms/folders/{parent.id}/")
        response = self._call_view(view, request, pk=str(parent.id))

        self.assertEqual(response.status_code, 200)
        children = response.data["children"]
        self.assertEqual(
            [row["name"] for row in children],
            ["Alpha Child", "Bravo Child", "Zulu Child"],
        )
        self.assertEqual([row["sequence_no"] for row in children], [1, 1, 2])

    def test_tree_endpoint_respects_sequence_order(self):
        root_a = Folder.objects.create(created_by=self.user, name="Root A", sequence_no=2)
        root_b = Folder.objects.create(created_by=self.user, name="Root B", sequence_no=1)
        Folder.objects.create(created_by=self.user, name="Child A2", parent=root_a, sequence_no=2)
        Folder.objects.create(created_by=self.user, name="Child A1", parent=root_a, sequence_no=1)

        view = FolderViewSet.as_view({"get": "tree"})
        request = self.factory.get("/dms/folders/tree/")
        response = self._call_view(view, request)

        self.assertEqual(response.status_code, 200)
        tree = response.data
        self.assertEqual([row["name"] for row in tree[:3]], ["References", "Root B", "Root A"])
        root_a_node = next(row for row in tree if row["name"] == "Root A")
        self.assertEqual(
            [row["name"] for row in root_a_node["children"]],
            ["Child A1", "Child A2"],
        )
        self.assertEqual([row["sequence_no"] for row in root_a_node["children"]], [1, 2])

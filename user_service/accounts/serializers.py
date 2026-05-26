from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework import serializers
from .models import User, UserAccess, UserAccessRole
from rest_framework import generics, permissions




from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import UserAccess, UserAccessRole, Attendance
from .permissions import is_org_admin_like

User = get_user_model()


import os
import uuid




from .face_engine import extract_single_embedding

# serializers.py

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers

from .models import UserAccess, UserAccessRole, USER_ROLE_CHOICES


class StageRoleInputSerializer(serializers.Serializer):
    """
    Ek stage + uske multiple roles
    """
    stage_id = serializers.IntegerField()
    roles = serializers.ListField(
        child=serializers.ChoiceField(choices=USER_ROLE_CHOICES)
    )


class PhaseStagesInputSerializer(serializers.Serializer):
    """
    Ek phase ke andar multiple stages
    """
    phase_id = serializers.IntegerField()
    stages = StageRoleInputSerializer(many=True)


class PurposePhasesInputSerializer(serializers.Serializer):
    """
    Ek purpose ke andar multiple phases
    """
    purpose_id = serializers.IntegerField()
    phases = PhaseStagesInputSerializer(many=True)


class ProjectStageAccessInputSerializer(serializers.Serializer):
    """
    ✅ Yahan per-project tree aayega
    """
    project_id = serializers.IntegerField()
    mappings = PurposePhasesInputSerializer(many=True)


class UserStageAccessMultiProjectSerializer(serializers.Serializer):
    """
    Ek user + multiple projects + unke purpose/phase/stage + roles
    """
    user_id = serializers.IntegerField()
    projects = ProjectStageAccessInputSerializer(many=True)

    def validate(self, attrs):
        # User exist check
        User = get_user_model()
        try:
            User.objects.get(pk=attrs["user_id"])
        except User.DoesNotExist:
            raise serializers.ValidationError({"user_id": ["User not found."]})
        return attrs

    def create(self, validated_data):
        User = get_user_model()
        user = User.objects.get(pk=validated_data["user_id"])
        projects = validated_data["projects"]

        created_accesses = []
        created_roles = []

        # 🔒 Atomic so partial write na ho
        with transaction.atomic():
            for project_block in projects:
                project_id = project_block["project_id"]

                for purpose_block in project_block["mappings"]:
                    purpose_id = purpose_block["purpose_id"]

                    for phase_block in purpose_block["phases"]:
                        phase_id = phase_block["phase_id"]

                        for stage_block in phase_block["stages"]:
                            stage_id = stage_block["stage_id"]
                            roles = stage_block["roles"]

                            # Intializer ko yahan se map nahi karna chahiye,
                            # kyunki woh poore project level par assign hota hai.
                            roles = [
                                r for r in roles
                                if r.lower() not in ["intializer", "initializer","project_manager","project_head" ]
                            ]

                            if not roles:
                                # Agar sirf initializer aaya tha, skip karo
                                continue

                            # 🔑 Per (user, project, purpose, phase, stage) ek UserAccess
                            access, _ = UserAccess.objects.get_or_create(
                                user=user,
                                project_id=project_id,
                                purpose_id=purpose_id,
                                phase_id=phase_id,
                                stage_id=stage_id,
                                defaults={
                                    # is stage ke andar sab checklist / categories
                                    "All_checklist": True,
                                    "all_cat": True,
                                },
                            )

                            if access not in created_accesses:
                                created_accesses.append(access)

                            # roles attach karo
                            for role in roles:
                                role_obj, created = UserAccessRole.objects.get_or_create(
                                    user_access=access,
                                    role=role,
                                )
                                if created:
                                    created_roles.append(role_obj)

        return {
            "user": user,
            "accesses": created_accesses,
            "roles": created_roles,
        }




# accounts/serializers.py

from rest_framework import serializers
from .models import UserAccess, UserAccessRole


class UserAccessRoleDetailSerializer(serializers.ModelSerializer):
    """
    Ek UserAccessRole + uska pure scope (UserAccess) flatten karke deta hai.
    Isko FE bhi use karega aur Checklist service bhi.
    """

    # user
    user_id = serializers.IntegerField(
        source="user_access.user_id", read_only=True
    )

    # location / scope
    project_id = serializers.IntegerField(
        source="user_access.project_id", read_only=True, allow_null=True
    )
    building_id = serializers.IntegerField(
        source="user_access.building_id", read_only=True, allow_null=True
    )
    zone_id = serializers.IntegerField(
        source="user_access.zone_id", read_only=True, allow_null=True
    )
    flat_id = serializers.IntegerField(
        source="user_access.flat_id", read_only=True, allow_null=True
    )

    # purpose / phase / stage
    purpose_id = serializers.IntegerField(
        source="user_access.purpose_id", read_only=True, allow_null=True
    )
    phase_id = serializers.IntegerField(
        source="user_access.phase_id", read_only=True, allow_null=True
    )
    stage_id = serializers.IntegerField(
        source="user_access.stage_id", read_only=True, allow_null=True
    )

    # checklist / category flags
    all_checklists = serializers.BooleanField(
        source="user_access.All_checklist", read_only=True
    )
    all_cat = serializers.BooleanField(
        source="user_access.all_cat", read_only=True
    )

    # category tree
    category = serializers.IntegerField(
        source="user_access.category", read_only=True, allow_null=True
    )
    category_level1 = serializers.IntegerField(
        source="user_access.CategoryLevel1", read_only=True, allow_null=True
    )
    category_level2 = serializers.IntegerField(
        source="user_access.CategoryLevel2", read_only=True, allow_null=True
    )
    category_level3 = serializers.IntegerField(
        source="user_access.CategoryLevel3", read_only=True, allow_null=True
    )
    category_level4 = serializers.IntegerField(
        source="user_access.CategoryLevel4", read_only=True, allow_null=True
    )
    category_level5 = serializers.IntegerField(
        source="user_access.CategoryLevel5", read_only=True, allow_null=True
    )
    category_level6 = serializers.IntegerField(
        source="user_access.CategoryLevel6", read_only=True, allow_null=True
    )

    class Meta:
        model = UserAccessRole
        fields = [
            "id",
            "role",
            "assigned_at",

            # user
            "user_id",

            # scope
            "project_id",
            "building_id",
            "zone_id",
            "flat_id",

            # stage tree
            "purpose_id",
            "phase_id",
            "stage_id",

            # checklist flags
            "all_checklists",
            "all_cat",

            # category tree
            "category",
            "category_level1",
            "category_level2",
            "category_level3",
            "category_level4",
            "category_level5",
            "category_level6",
        ]








# accounts/serializers.py
from rest_framework import serializers
from rest_framework import serializers

class AttendanceProjectQuerySerializer(serializers.Serializer):
    project_id = serializers.IntegerField()
    date = serializers.DateField(required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    roles = serializers.CharField(required=False, allow_blank=True)  # "STAFF,CHECKER,..."
    q = serializers.CharField(required=False, allow_blank=True)
    page = serializers.IntegerField(required=False, min_value=1, default=1)
    page_size = serializers.IntegerField(required=False, min_value=1, max_value=200, default=50)

    def validate(self, data):
        d, s, e = data.get("date"), data.get("start_date"), data.get("end_date")
        # exactly one of (date) OR (start_date & end_date)
        if d and (s or e):
            raise serializers.ValidationError("Provide either 'date' OR 'start_date' & 'end_date' (not both).")
        if (s and not e) or (e and not s):
            raise serializers.ValidationError("Provide both 'start_date' and 'end_date'.")
        if not d and not (s and e):
            raise serializers.ValidationError("Provide 'date' OR 'start_date' & 'end_date'.")
        return data

    def roles_list(self):
        """
        Expand requested roles to include DB-friendly synonyms/legacy spellings.
        NOTE: We are NOT changing models—just broadening the query to match both
        'Intializer' (legacy) and 'INITIALIZER' (clean), etc.
        """
        raw = (self.validated_data.get("roles") or "").strip()

        # default roles to use when the query param is empty
        # include legacy 'Intializer' so DB lookups match
        default_inputs = [
            "STAFF", "CHECKER", "MAKER", "SUPERVISOR", "MANAGER", "ADMIN",
            "Intializer",          # legacy spelling (DB choice)
            "SECURITY_GUARD",
        ]

        asked = default_inputs if not raw else [r.strip() for r in raw.split(",") if r.strip()]

        def expand_one(r: str):
            u = r.strip().upper()
            # initializer family -> include both legacy and clean variants
            if u in {"INITIALIZER", "INTIALIZER", "INITIALISER", "INIT", "INITIATOR"}:
                return ["Intializer", "INITIALIZER", "INTIALIZER", "Initializer"]
            # security guard synonyms
            if u in {"SECURITY_GUARD", "SECURITY", "GUARD"}:
                return ["SECURITY_GUARD", "SECURITY", "GUARD"]
            # otherwise keep some common case forms
            return [r, u, r.title()]

        expanded = []
        for r in asked:
            expanded.extend(expand_one(r))

        # de-duplicate while preserving order
        seen, result = set(), []
        for x in expanded:
            if x not in seen:
                seen.add(x)
                result.append(x)
        return result






User = get_user_model()


# accounts/serializers.py (paste this class)

from django.contrib.auth import get_user_model
from rest_framework import serializers
from .face_engine import extract_single_embedding

User = get_user_model()

class FaceTemplateEnrollSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    photo = serializers.ImageField()
    replace = serializers.BooleanField(required=False, default=False)  # overwrite existing templates?

    def validate_user_id(self, v):
        try:
            self._user = User.objects.get(pk=v)
        except User.DoesNotExist:
            raise serializers.ValidationError("User not found.")
        return v

    def create(self, validated_data):
        user = self._user
        photo = validated_data["photo"]

        # 1) Extract face embedding (also verifies a face is present)
        try:
            vec = extract_single_embedding(photo)
        except Exception as e:
            raise serializers.ValidationError({"photo": f"Face extraction failed: {e}"})

        # 2) Rewind the file pointer before saving to ImageField
        try:
            photo.seek(0)
        except Exception:
            pass

        # 3) Save the raw image on the user (MEDIA_ROOT/user_photos/...)
        user.photo = photo  # or: user.photo.save(photo.name, photo, save=False)

        # 4) Store/replace templates
        if validated_data.get("replace"):
            user.face_templates = [vec]
        else:
            templates = list(user.face_templates or [])
            templates.append(vec)
            user.face_templates = templates

        # 5) Persist both fields
        user.save(update_fields=["face_templates", "photo"])

        # 6) Return data UI can use immediately
        return {
            "user_id": user.id,
            "templates_count": len(user.face_templates or []),
            "mode": "replace" if validated_data.get("replace") else "append",
            "photo_url": (user.photo.url if user.photo else None),
        }



# -------------------------------
# helpers
# -------------------------------
def _digits_only(value: str) -> str:
    return "".join(ch for ch in str(value) if ch.isdigit())

def _dedupe_username(base: str) -> str:
    cand = base
    i = 1
    while User.objects.filter(username=cand).exists():
        cand = f"{base}{i}"
        i += 1
    return cand




class StaffListQuerySerializer(serializers.Serializer):
    project_id = serializers.IntegerField()
    q = serializers.CharField(required=False, allow_blank=True)

class StaffUserSerializer(serializers.ModelSerializer):
    # will be annotated in the view
    roles = serializers.ListField(child=serializers.CharField(), read_only=True)

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name",
            "email", "phone_number", "photo", "roles"
        ]

# ===============================
# Staff onboarding
# ===============================
class StaffOnboardSerializer(serializers.Serializer):
    project_id = serializers.IntegerField()
    first_name = serializers.CharField()
    last_name  = serializers.CharField(required=False, allow_blank=True, default="")
    phone_number = serializers.CharField()
    adharcard_nummber = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    photo = serializers.ImageField(required=True)

    def validate_phone_number(self, v):
        v = _digits_only(v)
        if len(v) < 8:
            raise serializers.ValidationError("Phone number too short.")
        return v

    def validate_adharcard_nummber(self, v):
        if v in (None, ""):
            return v
        v = _digits_only(v)
        if len(v) != 12:
            raise serializers.ValidationError("Aadhaar must be exactly 12 digits.")
        return v

    def create(self, validated):
        """
        1) Extract face embedding FIRST (rewind-safe).
        2) Create user with STAFF access to project.
        """
        request = self.context.get("request")
        photo = validated["photo"]

        # --- 1) face template
        from .face_engine import extract_single_embedding
        try:
            face_vec = extract_single_embedding(photo)  # file_to_bgr inside handles seek(0)
        except Exception as e:
            raise serializers.ValidationError({"photo": f"Face extraction failed: {e}"})

        # ensure file pointer is at 0 before saving to ImageField
        try:
            photo.seek(0)
        except Exception:
            pass

        # --- 2) create user
        username = _dedupe_username(validated["phone_number"])
        user = User.objects.create(
            username=username,
            first_name=validated["first_name"],
            last_name=validated.get("last_name") or "",
            phone_number=validated["phone_number"],
            adharcard_nummber=validated.get("adharcard_nummber"),
            photo=photo,
            created_by=(request.user if request and request.user.is_authenticated else None),
        )
        user.set_unusable_password()
        # store single template for now
        user.face_templates = [face_vec]
        user.save()

        # link to project + STAFF role
        ua = UserAccess.objects.create(user=user, project_id=validated["project_id"], active=True)
        UserAccessRole.objects.create(user_access=ua, role="STAFF")

        return user


class AttendanceMarkSerializer(serializers.Serializer):
    """
    POST for check-in / check-out (auto):
      - user_id
      - project_id
      - lat, lon
      - photo (for face verification)
      - optional: force_action = "IN" or "OUT" (default auto by open record)
    """
    user_id = serializers.IntegerField()
    project_id = serializers.IntegerField()
    lat = serializers.FloatField(required=False, allow_null=True)
    lon = serializers.FloatField(required=False, allow_null=True)
    photo = serializers.ImageField(required=True)
    force_action = serializers.ChoiceField(choices=["IN", "OUT"], required=False, allow_null=True)

    def validate(self, attrs):
        # if one of lat/lon is provided, require both
        lat, lon = attrs.get("lat"), attrs.get("lon")
        if (lat is None) ^ (lon is None):
            raise serializers.ValidationError("Provide both lat and lon, or neither.")
        return attrs





class AttendanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attendance
        fields = [
            "id", "user_id", "project_id",
            "check_in_at", "check_out_at",
            "lat_in", "lon_in", "lat_out", "lon_out",
            "face_distance_in", "face_distance_out",
            "is_match_in", "is_match_out",
            "created_at",
        ]


class AttendanceListQuerySerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    project_id = serializers.IntegerField()
    # either a single date (YYYY-MM-DD) or a range
    date = serializers.DateField(required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)

    def validate(self, attrs):
        if not attrs.get("date") and not (attrs.get("start_date") and attrs.get("end_date")):
            raise serializers.ValidationError("Provide either 'date' or 'start_date' + 'end_date'.")
        return attrs




# accounts/serializers.py

from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()

class UserSerializer(serializers.ModelSerializer):
    photo_url = serializers.SerializerMethodField(read_only=True)
    profile_image = serializers.SerializerMethodField(read_only=True)  # alias for frontend
    signature_url = serializers.SerializerMethodField(read_only=True)  # 👈 NEW

    class Meta:
        model = User
        fields = [
            'id', 'username', 'first_name', 'last_name', 'email', 'phone_number',
            'user_type', 'contractor_name','is_safetyOfficer',
            'has_access', 'is_client', 'is_manager','is_project_manager','is_project_head',
            'org', 'company', 'entity', 'password', 'created_by',
            'photo', 'photo_url', 'profile_image','signature','signature_url','signature_width','signature_height',   # <- include both
        ]
        extra_kwargs = {
            'password': {'write_only': True},
            'photo': {'required': False, 'allow_null': True},
            'signature': {'required': False, 'allow_null': True},
        }
        read_only_fields = ('photo_url', 'profile_image','signature_url')
    
    
    def validate(self, attrs):
        attrs = super().validate(attrs)

        user_type = attrs.get("user_type", getattr(self.instance, "user_type", "INTERNAL"))
        contractor_name = attrs.get("contractor_name", getattr(self.instance, "contractor_name", None))
        org_id = attrs.get("org", getattr(self.instance, "org", None))
        raw_safety = attrs.get("is_safetyOfficer", getattr(self.instance, "is_safetyOfficer", False))

        if user_type == "EXTERNAL":
            if not contractor_name or not str(contractor_name).strip():
                raise serializers.ValidationError({
                    "contractor_name": "This field is required when user type is EXTERNAL."
                })
        else:
            # INTERNAL
            if not org_id:
                raise serializers.ValidationError({
                    "org": "Organization is required when user type is INTERNAL."
                })
        
        if isinstance(raw_safety, str):
            attrs["is_safetyOfficer"] = raw_safety.strip().lower() in ("true", "1", "yes", "y", "on")
        else:
            attrs["is_safetyOfficer"] = bool(raw_safety)

        return attrs
    
    
    def _fetch_org_name(self, org_id):
        if not org_id:
            return None

        request = self.context.get("request")
        auth_header = None
        if request:
            auth_header = request.META.get("HTTP_AUTHORIZATION")

        try:
            from accounts.views import ORG_SERVICE_URL
            import requests

            base = str(ORG_SERVICE_URL).rstrip("/")
            url = f"{base}/organizations/{org_id}/"

            headers = {}
            if auth_header:
                headers["Authorization"] = auth_header

            resp = requests.get(url, headers=headers, timeout=5)
            if resp.status_code == 200:
                data = resp.json() or {}
                return data.get("name") or data.get("org_name")
        except Exception:
            return None

        return None
    

    def _abs_photo_url(self, obj):
        """Return absolute URL if request in context; guard when no file."""
        try:
            has_file = getattr(obj, "photo", None) and getattr(obj.photo, "name", "")
            if not has_file:
                return None
            url = obj.photo.url
        except Exception:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url




    def _abs_file_url(self, obj, field_name: str):
        file_field = getattr(obj, field_name, None)
        try:
            has_file = file_field and getattr(file_field, "name", "")
            if not has_file:
                return None
            url = file_field.url
        except Exception:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url




    def get_photo_url(self, obj):
        return self._abs_photo_url(obj)

    def get_profile_image(self, obj):
        # keep both keys consistent for the client
        return self._abs_photo_url(obj)


    def get_signature_url(self, obj):
        # 👈 FE yahi use karega "Import from profile" ke liye
        return self._abs_file_url(obj, "signature")



# //////////////////////////////////// OLD CREATE FUNCTION //////////////////////////
    # def create(self, validated_data):
    #     password = validated_data.pop('password', None)
    #     created_by = validated_data.pop('created_by', None)
    #     user = User(**validated_data)  # 'photo' (if provided) is included automatically
    #     if created_by:
    #         user.created_by = created_by
    #     if password:
    #         user.set_password(password)
    #     user.save()
    #     return user
    
# /////////////////////////////////////// NEW CODE ///////////////////////////////////////
    
    def create(self, validated_data):
        password = validated_data.pop('password', None)
        created_by = validated_data.pop('created_by', None)

        requester = self.context.get("request").user if self.context.get("request") else None

        if "is_manager" in validated_data:
            if not requester or not getattr(requester, "is_staff", False):
                validated_data["is_manager"] = False

        user_type = validated_data.get("user_type", "INTERNAL")

        if user_type == "INTERNAL":
            org_id = validated_data.get("org")
            org_name = self._fetch_org_name(org_id)
            validated_data["contractor_name"] = org_name or ""
        else:
            validated_data["contractor_name"] = (validated_data.get("contractor_name") or "").strip()

        user = User(**validated_data)
        if created_by:
            user.created_by = created_by
        if password:
            user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)

        user_type = validated_data.get("user_type", instance.user_type)
        org_id = validated_data.get("org", instance.org)

        if user_type == "INTERNAL":
            org_name = self._fetch_org_name(org_id)
            validated_data["contractor_name"] = org_name or ""
        elif "contractor_name" in validated_data:
            validated_data["contractor_name"] = (validated_data.get("contractor_name") or "").strip()

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if password:
            instance.set_password(password)

        instance.save()
        return instance


class UserAccessRoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserAccessRole
        fields = [ 'role']


class UserAccessSerializer(serializers.ModelSerializer):
    roles = UserAccessRoleSerializer(many=True, read_only=True)
    class Meta:
        model = UserAccess
        fields = [
            'id',
            'user',
            'project_id',
            'building_id',
            'zone_id',
            'flat_id',
            'active',
            'created_at',
            'All_checklist',
            'category',
            'purpose_id',
            'phase_id',
            'stage_id',
            'all_cat',   # ✅ already included
            'CategoryLevel1',
            'CategoryLevel2',
            'CategoryLevel3',
            'CategoryLevel4',
            'CategoryLevel5',
            'CategoryLevel6',
            'roles',
        ]


class UserAccessWithRolesCreateSerializer(serializers.ModelSerializer):
    roles = UserAccessRoleSerializer(many=True, write_only=True)
    user_id = serializers.IntegerField(write_only=True)
    all_cat = serializers.BooleanField(required=False)   # ✅ ADD

    class Meta:
        model = UserAccess
        fields = [
            'user_id',
            'project_id', 'building_id', 'zone_id', 'flat_id',
            'active', 'category', 'CategoryLevel1', 'roles',
            'all_cat',   # ✅ ADD
        ]

    def validate_user_id(self, value):
        if not User.objects.filter(pk=value).exists():
            raise serializers.ValidationError("User with this id does not exist.")
        return value

    def create(self, validated_data):
        roles_data = validated_data.pop('roles')
        user_id = validated_data.pop('user_id')
        user = User.objects.get(pk=user_id)
        validated_data.setdefault('all_cat', False)   # ✅ ADD DEFAULT
        user_access = UserAccess.objects.create(user=user, **validated_data)
        roles = [UserAccessRole.objects.create(user_access=user_access, **role_data) for role_data in roles_data]
        return {
            "access": user_access,
            "roles": roles,
            "user": user
        }


import requests
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer



# accounts/serializers.py

import requests
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
"""
class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    BASE_API_URL = "https://konstruct.world/projects"

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # -------- Safe photo URL extraction ----------
        # Accessing .url when no file exists can raise ValueError,
        # so guard with .name
        photo_url = None
        try:
            if getattr(user, "photo", None) and getattr(user.photo, "name", ""):
                photo_url = user.photo.url
        except Exception:
            photo_url = None

        # -------- Basic user info in token -----------
        token["user_id"] = user.id
        token["username"] = user.username
        token["email"] = user.email
        token["phone_number"] = getattr(user, "phone_number", None)
        token["has_access"] = getattr(user, "has_access", True)
        token["is_client"] = getattr(user, "is_client", False)
        token["is_manager"] = getattr(user, "is_manager", False)
        token["org"] = getattr(user, "org", None)
        token["company"] = getattr(user, "company", None)
        token["entity"] = getattr(user, "entity", None)
        token["superadmin"] = bool(getattr(user, "is_staff", False))
        token["photo"] = photo_url
        token["profile_image"] = photo_url  # alias for frontend

        user_roles = []
        accesses_list = []

        # Use the freshly-minted access token to call the Projects service
        auth_token = str(token.access_token)

        def fetch_data(endpoint, pk, detail=False):
            if not pk:
                return None
            if endpoint == "categories" and detail:
                url = f"{cls.BASE_API_URL}/{endpoint}/{pk}/detail/"
            elif endpoint == "projects":
                url = f"{cls.BASE_API_URL}/projects/{pk}/"
            else:
                url = f"{cls.BASE_API_URL}/{endpoint}/{pk}/"

            headers = {"Authorization": f"Bearer {auth_token}"}
            try:
                resp = requests.get(url, headers=headers, timeout=3)
                if resp.status_code == 200:
                    if detail:
                        return resp.json()
                    data = resp.json() or {}
                    # prefer a name-ish field
                    return data.get("name") or data.get("number") or data.get("title")
                else:
                    # Log-friendly print; won't break login if service is down
                    print(f"FAILED: {url}, status={resp.status_code}, error={resp.text}")
            except Exception as e:
                print(f"Failed to fetch {endpoint}/{pk}: {e}")
            return None

        # Build roles & enriched accesses
        for access in getattr(user, "accesses", []).all():
            roles = [role.role for role in access.roles.all()]
            user_roles.extend(roles)

            access_data = {
                "project_id": access.project_id,
                "project_name": fetch_data("projects", access.project_id),

                "building_id": access.building_id,
                "building_name": fetch_data("buildings", access.building_id),

                "zone_id": access.zone_id,
                "zone_name": fetch_data("zones", access.zone_id),

                "flat_id": access.flat_id,
                "flat_name": fetch_data("flats", access.flat_id),

                "category": access.category,
                "category_detail": fetch_data("categories", access.category, detail=True),

                "category_level1": access.CategoryLevel1,
                "category_level1_name": fetch_data("category-level1", access.CategoryLevel1),

                "category_level2": access.CategoryLevel2,
                "category_level2_name": fetch_data("category-level2", access.CategoryLevel2),

                "category_level3": access.CategoryLevel3,
                "category_level3_name": fetch_data("category-level3", access.CategoryLevel3),

                "category_level4": access.CategoryLevel4,
                "category_level4_name": fetch_data("category-level4", access.CategoryLevel4),

                "category_level5": access.CategoryLevel5,
                "category_level5_name": fetch_data("category-level5", access.CategoryLevel5),

                "category_level6": access.CategoryLevel6,
                "category_level6_name": fetch_data("category-level6", access.CategoryLevel6),

                "roles": roles,
                "active": access.active,
                "all_cat": getattr(access, "all_cat", False),
            }
            accesses_list.append(access_data)

        token["roles"] = list(set(user_roles))
        token["accesses"] = accesses_list

        return token

"""
"""
class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    BASE_API_URL = "https://konstruct.world/projects"

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # -------- Safe photo URL extraction ----------
        # Accessing .url when no file exists can raise ValueError,
        # so guard with .name
        photo_url = None
        try:
            if getattr(user, "photo", None) and getattr(user.photo, "name", ""):
                photo_url = user.photo.url
        except Exception:
            photo_url = None

        # -------- Basic user info in token -----------
        token["user_id"] = user.id
        token["username"] = user.username
        token["email"] = user.email
        token["phone_number"] = getattr(user, "phone_number", None)
        token["has_access"] = getattr(user, "has_access", True)
        token["is_client"] = getattr(user, "is_client", False)
        token["is_manager"] = getattr(user, "is_manager", False)
        token["org"] = getattr(user, "org", None)
        token["company"] = getattr(user, "company", None)
        token["entity"] = getattr(user, "entity", None)
        token["superadmin"] = bool(getattr(user, "is_staff", False))
        token["photo"] = photo_url
        token["profile_image"] = photo_url  # alias for frontend

        user_roles = []
        accesses_list = []

        # 🔴 NEW: watcher-role ke projects collect karne ke liye sets
        project_manager_projects = set()
        project_head_projects = set()

        # Use the freshly-minted access token to call the Projects service
        auth_token = str(token.access_token)

        def fetch_data(endpoint, pk, detail=False):
            if not pk:
                return None
            if endpoint == "categories" and detail:
                url = f"{cls.BASE_API_URL}/{endpoint}/{pk}/detail/"
            elif endpoint == "projects":
                url = f"{cls.BASE_API_URL}/projects/{pk}/"
            else:
                url = f"{cls.BASE_API_URL}/{endpoint}/{pk}/"

            headers = {"Authorization": f"Bearer {auth_token}"}
            try:
                resp = requests.get(url, headers=headers, timeout=3)
                if resp.status_code == 200:
                    if detail:
                        return resp.json()
                    data = resp.json() or {}
                    # prefer a name-ish field
                    return data.get("name") or data.get("number") or data.get("title")
                else:
                    # Log-friendly print; won't break login if service is down
                    print(f"FAILED: {url}, status={resp.status_code}, error={resp.text}")
            except Exception as e:
                print(f"Failed to fetch {endpoint}/{pk}: {e}")
            return None

        # Build roles & enriched accesses
        for access in getattr(user, "accesses", []).all():
            roles = [role.role for role in access.roles.all()]
            user_roles.extend(roles)

            # 🔴 NEW: yahan se watcher-role ke project collect kar rahe hain
            upper_roles = {str(r).upper() for r in roles}
            if access.project_id:
                if "PROJECT_MANAGER" in upper_roles:
                    project_manager_projects.add(access.project_id)
                if "PROJECT_HEAD" in upper_roles:
                    project_head_projects.add(access.project_id)

            access_data = {
                "project_id": access.project_id,
                "project_name": fetch_data("projects", access.project_id),

                "building_id": access.building_id,
                "building_name": fetch_data("buildings", access.building_id),

                "zone_id": access.zone_id,
                "zone_name": fetch_data("zones", access.zone_id),

                "flat_id": access.flat_id,
                "flat_name": fetch_data("flats", access.flat_id),

                "category": access.category,
                "category_detail": fetch_data("categories", access.category, detail=True),

                "category_level1": access.CategoryLevel1,
                "category_level1_name": fetch_data("category-level1", access.CategoryLevel1),

                "category_level2": access.CategoryLevel2,
                "category_level2_name": fetch_data("category-level2", access.CategoryLevel2),

                "category_level3": access.CategoryLevel3,
                "category_level3_name": fetch_data("category-level3", access.CategoryLevel3),

                "category_level4": access.CategoryLevel4,
                "category_level4_name": fetch_data("category-level4", access.CategoryLevel4),

                "category_level5": access.CategoryLevel5,
                "category_level5_name": fetch_data("category-level5", access.CategoryLevel5),

                "category_level6": access.CategoryLevel6,
                "category_level6_name": fetch_data("category-level6", access.CategoryLevel6),

                "roles": roles,
                "active": access.active,
                "all_cat": getattr(access, "all_cat", False),
            }
            accesses_list.append(access_data)

        # 👇 existing behaviour – untouched
        token["roles"] = list(set(user_roles))
        token["accesses"] = accesses_list

        # 🔴 NEW: extra flags, logic ko touch nahi karte
        token["project_manager_projects"] = list(project_manager_projects)
        token["project_head_projects"] = list(project_head_projects)
        token["is_project_manager"] = bool(project_manager_projects)
        token["is_project_head"] = bool(project_head_projects)

        return token

"""

class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    # BASE_API_URL = "https://konstruct.world/projects"
    BASE_API_URL = "http://localhost:8002/api"

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # -------- Safe photo URL extraction ----------
        # Accessing .url when no file exists can raise ValueError,
        # so guard with .name
        photo_url = None
        signature_url = None
        try:
            if getattr(user, "photo", None) and getattr(user.photo, "name", ""):
                photo_url = user.photo.url
        except Exception:
            photo_url = None




        try:
            if getattr(user, "signature", None) and getattr(user.signature, "name", ""):
                signature_url = user.signature.url
        except Exception:
            signature_url = None


        # -------- Basic user info in token -----------
        token["user_id"] = user.id
        token["username"] = user.username
        token["email"] = user.email
        token["phone_number"] = getattr(user, "phone_number", None)
        token["has_access"] = getattr(user, "has_access", True)
        token["is_client"] = getattr(user, "is_client", False)
        token["is_manager"] = getattr(user, "is_manager", False)
        
        # ✅ Safety checker pool flag
        token["is_safetyOfficer"] = bool(getattr(user, "is_safetyOfficer", False))
        token["is_safety_officer"] = bool(getattr(user, "is_safetyOfficer", False))
        
        token["user_type"] = getattr(user, "user_type", "")
        token["contractor_name"] = getattr(user, "contractor_name", "")

        # If available in your org model/user relation:
        token["org_name"] = getattr(getattr(user, "org_obj", None), "name", "") or ""
        
        token["org"] = getattr(user, "org", None)
        token["company"] = getattr(user, "company", None)
        token["entity"] = getattr(user, "entity", None)
        token["superadmin"] = bool(getattr(user, "is_staff", False))
        token["photo"] = photo_url
        token["profile_image"] = photo_url  # alias for frontend

        # NEW: unified org-admin flag (backward compatible)
        token["is_org_admin"] = is_org_admin_like(user)

        token["signature_url"] = signature_url
        token["signature_width"] = getattr(user, "signature_width", None)
        token["signature_height"] = getattr(user, "signature_height", None)

        user_roles = []
        accesses_list = []

        # 🔴 NEW: watcher-role ke projects collect karne ke liye sets
        project_manager_projects = set()
        project_head_projects = set()

        # Use the freshly-minted access token to call the Projects service
        auth_token = str(token.access_token)

        def fetch_data(endpoint, pk, detail=False):
            if not pk:
                return None
            if endpoint == "categories" and detail:
                url = f"{cls.BASE_API_URL}/{endpoint}/{pk}/detail/"
            elif endpoint == "projects":
                url = f"{cls.BASE_API_URL}/projects/{pk}/"
            else:
                url = f"{cls.BASE_API_URL}/{endpoint}/{pk}/"

            headers = {"Authorization": f"Bearer {auth_token}"}
            try:
                resp = requests.get(url, headers=headers, timeout=3)
                if resp.status_code == 200:
                    if detail:
                        return resp.json()
                    data = resp.json() or {}
                    # prefer a name-ish field
                    return data.get("name") or data.get("number") or data.get("title")
                else:
                    # Log-friendly print; won't break login if service is down
                    print(f"FAILED: {url}, status={resp.status_code}, error={resp.text}")
            except Exception as e:
                print(f"Failed to fetch {endpoint}/{pk}: {e}")
            return None

        # Build roles & enriched accesses
        for access in getattr(user, "accesses", []).all():
            roles = [role.role for role in access.roles.all()]
            user_roles.extend(roles)

            # 🔴 NEW: yahan se watcher-role ke project collect kar rahe hain
            upper_roles = {str(r).upper() for r in roles}
            if access.project_id:
                if "PROJECT_MANAGER" in upper_roles:
                    project_manager_projects.add(access.project_id)
                if "PROJECT_HEAD" in upper_roles:
                    project_head_projects.add(access.project_id)

            access_data = {
                "project_id": access.project_id,
                "project_name": fetch_data("projects", access.project_id),

                "building_id": access.building_id,
                "building_name": fetch_data("buildings", access.building_id),

                "zone_id": access.zone_id,
                "zone_name": fetch_data("zones", access.zone_id),

                "flat_id": access.flat_id,
                "flat_name": fetch_data("flats", access.flat_id),

                "category": access.category,
                "category_detail": fetch_data("categories", access.category, detail=True),

                "category_level1": access.CategoryLevel1,
                "category_level1_name": fetch_data("category-level1", access.CategoryLevel1),

                "category_level2": access.CategoryLevel2,
                "category_level2_name": fetch_data("category-level2", access.CategoryLevel2),

                "category_level3": access.CategoryLevel3,
                "category_level3_name": fetch_data("category-level3", access.CategoryLevel3),

                "category_level4": access.CategoryLevel4,
                "category_level4_name": fetch_data("category-level4", access.CategoryLevel4),

                "category_level5": access.CategoryLevel5,
                "category_level5_name": fetch_data("category-level5", access.CategoryLevel5),

                "category_level6": access.CategoryLevel6,
                "category_level6_name": fetch_data("category-level6", access.CategoryLevel6),

                "roles": roles,
                "active": access.active,
                "all_cat": getattr(access, "all_cat", False),
            }
            accesses_list.append(access_data)

        # 👇 existing behaviour – untouched
        token["roles"] = list(set(user_roles))
        token["accesses"] = accesses_list

        # 🔴 NEW: extra flags, logic ko touch nahi karte
        token["project_manager_projects"] = list(project_manager_projects)
        token["project_head_projects"] = list(project_head_projects)
        token["is_project_manager"] = bool(project_manager_projects)
        token["is_project_head"] = bool(project_head_projects)

        # 🔴 EXTRA: agar User model pe flags set hain, unko bhi respect karo
        # (existing calculation override nahi karte, sirf true kar sakte hain)
        try:
            if getattr(user, "is_project_manager", False):
                token["is_project_manager"] = True
            if getattr(user, "is_project_head", False):
                token["is_project_head"] = True
        except Exception:
            # defensive only, kisi bhi error pe login break nahi karna
            pass

        return token




class UserWithAccessesSerializer(serializers.ModelSerializer):
    accesses = UserAccessSerializer(many=True, read_only=True)
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'phone_number', 'accesses']

    def validate(self, attrs):
        data = super().validate(attrs)
        user_roles = []
        for access in self.user.accesses.all():
            for role in access.roles.all():
                user_roles.append(role.role)
        data['user'] = {
            'user_id': self.user.id,
            'username': self.user.username,
            'first_name': self.user.first_name,
            'last_name': self.user.last_name,
            'email': self.user.email,
            'phone_number': self.user.phone_number,
            'date_joined': self.user.date_joined.strftime("%Y-%m-%d"),
            'last_login': self.user.last_login.strftime("%Y-%m-%d") if self.user.last_login else None,
            'has_access': self.user.has_access,
            'is_client': self.user.is_client,
            'is_manager': self.user.is_manager,
            'org': self.user.org,
            'company': self.user.company,
            'entity': self.user.entity,
            'superadmin': self.user.is_staff,
            'roles': list(set(user_roles))
        }
        return data


class UserAccessCreateSerializer(serializers.ModelSerializer):
    All_checklist = serializers.BooleanField(required=False)
    all_cat = serializers.BooleanField(required=False)   # ✅ ADD
    purpose_id = serializers.IntegerField(required=False, allow_null=True)
    phase_id = serializers.IntegerField(required=False, allow_null=True)
    stage_id = serializers.IntegerField(required=False, allow_null=True)

    class Meta:
        model = UserAccess
        fields = [
            'project_id',
            'building_id',
            'zone_id',
            'flat_id',
            'active',
            'All_checklist',
            'all_cat',    # ✅ ADD
            'purpose_id',
            'phase_id',
            'stage_id',
            'category',
            'CategoryLevel1',
            'CategoryLevel2',
            'CategoryLevel3',
            'CategoryLevel4',
            'CategoryLevel5',
            'CategoryLevel6',
        ]
        extra_kwargs = {
            'All_checklist': {'required': False},
            'purpose_id': {'required': False, 'allow_null': True},
            'phase_id':  {'required': False, 'allow_null': True},
            'stage_id':  {'required': False, 'allow_null': True},
        }

    def validate(self, attrs):
        for k in ('purpose_id', 'phase_id', 'stage_id'):
            if attrs.get(k) == "":
                attrs[k] = None
        return attrs


from django.db import transaction
from rest_framework import serializers

class UserAccessFullSerializer(serializers.Serializer):
    user = UserSerializer()
    access = UserAccessCreateSerializer()
    roles = UserAccessRoleSerializer(many=True)

    def create(self, validated_data):
        with transaction.atomic():
            user_data = validated_data.pop('user')
            access_data = validated_data.pop('access')
            roles_data = validated_data.pop('roles')

            user_serializer = UserSerializer()
            user = user_serializer.create(user_data)

            access_data.setdefault('All_checklist', False)
            access_data.setdefault('all_cat', False)   # ✅ ADD
            access_data.setdefault('purpose_id', None)
            access_data.setdefault('phase_id', None)
            access_data.setdefault('stage_id', None)

            user_access = UserAccess.objects.create(user=user, **access_data)

            role_objs = []
            for role in roles_data:
                role_obj = UserAccessRole.objects.create(user_access=user_access, **role)
                role_objs.append(role_obj)

            return {
                "user": user,
                "access": user_access,
                "roles": role_objs
            }



# accounts/serializers.py (append)

from .models import UserDevice

class UserDeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserDevice
        fields = [
            "id", "user", "token", "platform", "device_id", "app",
            "is_active", "last_seen", "created_at", "meta"
        ]
        read_only_fields = ["id", "last_seen", "created_at"]







# accounts/serializers.py

from django.contrib.auth import get_user_model
from rest_framework import serializers

User = get_user_model()

"""

class SimpleUserSerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "display_name",
        ]

    def get_display_name(self, obj):
        # agar full_name field hai to wo use karo
        full_name = getattr(obj, "full_name", None)
        if full_name:
            return full_name

        name = " ".join(p for p in [obj.first_name, obj.last_name] if p)
        return name or obj.username or obj.email

"""




from .models import UserAccessRole  # ensure import exists (top pe already hai to skip)

class SimpleUserSerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()  # primary role

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "display_name",
            "roles",   # ✅ NEW
            "role",    # ✅ NEW
        ]

    def get_display_name(self, obj):
        full_name = getattr(obj, "full_name", None)
        if full_name:
            return full_name

        name = " ".join(p for p in [obj.first_name, obj.last_name] if p)
        return name or obj.username or obj.email

    def get_roles(self, obj):
        # ✅ best path: view se precomputed roles map aaya hoga
        roles_by_user = self.context.get("roles_by_user")
        if roles_by_user is not None:
            return sorted(list(roles_by_user.get(obj.id, set())))

        # fallback (avoid if possible): DB query
        project_id = self.context.get("project_id")
        if not project_id:
            return []

        qs = (
            UserAccessRole.objects
            .filter(user_access__user_id=obj.id,
                    user_access__project_id=project_id,
                    user_access__active=True)
            .values_list("role", flat=True)
            .distinct()
        )
        return sorted({str(r).upper() for r in qs if r})

    def get_role(self, obj):
        roles = self.get_roles(obj)
        if not roles:
            return None

        ROLE_PRIORITY = self.context.get("role_priority") or [
            "ADMIN",
            "PROJECT_HEAD",
            "PROJECT_MANAGER",
            "SUPERVISOR",
            "CHECKER",
            "MAKER",
            "STAFF",
            "SECURITY_GUARD",
            "INTIALIZER",
        ]

        roles_set = set(roles)
        for r in ROLE_PRIORITY:
            if r in roles_set:
                return r

        return roles[0]

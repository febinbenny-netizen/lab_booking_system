import re

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from .models import AdminProfile, Profile

# ---- College email rule: only name@university.in is accepted at sign-up ----
ALLOWED_EMAIL_DOMAIN = "university.in"          # change this one line if the domain ever changes
COLLEGE_EMAIL_RE = re.compile(r"^[a-z0-9._-]+@" + re.escape(ALLOWED_EMAIL_DOMAIN) + r"$")

# ---- ID card photo rules (same pattern as the Django file-upload practical) ----
ID_CARD_EXTENSIONS = [".jpg", ".jpeg", ".png"]
ID_CARD_FORMATS = ["JPEG", "PNG"]
ID_CARD_MAX_SIZE = 2 * 1024 * 1024          # 2 MB


def validate_id_card_photo(photo):
    """Shared by signup and the upload page. Only inspects NEW uploads."""
    if not photo:
        raise forms.ValidationError("ID card photo is required.")

    if isinstance(photo, UploadedFile):
        parts = photo.name.lower().rsplit(".", 1)
        if len(parts) != 2 or "." + parts[1] not in ID_CARD_EXTENSIONS:
            raise forms.ValidationError("Only JPG, JPEG and PNG images are allowed.")

        if photo.size > ID_CARD_MAX_SIZE:
            raise forms.ValidationError("Image size must not exceed 2 MB.")

        # forms.ImageField has already opened the file with Pillow, so this checks the
        # real content, not just the extension.
        image = getattr(photo, "image", None)
        if image is not None and image.format not in ID_CARD_FORMATS:
            raise forms.ValidationError("The file content is not a valid JPEG or PNG image.")
    return photo


class SignupForm(UserCreationForm):
    first_name = forms.CharField(max_length=150, label="Full name")
    email = forms.EmailField(
        label="College email ID",
        help_text=f"Only college addresses are accepted: name@{ALLOWED_EMAIL_DOMAIN}",
        widget=forms.EmailInput(attrs={"placeholder": f"name@{ALLOWED_EMAIL_DOMAIN}"}),
    )
    # Lab administrators are NOT selectable here; assign them from the admin site.
    role = forms.ChoiceField(choices=[(Profile.STUDENT, "Student"), (Profile.FACULTY, "Faculty")])
    department = forms.CharField(max_length=100, required=False)
    phone = forms.CharField(max_length=15, required=False)
    id_card_photo = forms.ImageField(
        label="ID card photo",
        required=True,
        help_text="Compulsory. JPG or PNG, maximum 2 MB. Visible only to lab administrators.",
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "email", "role", "department", "phone",
                  "id_card_photo", "password1", "password2"]

    def clean_id_card_photo(self):
        return validate_id_card_photo(self.cleaned_data.get("id_card_photo"))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if not COLLEGE_EMAIL_RE.match(email):
            raise forms.ValidationError(
                f"Sign-up is only for college email IDs in the format name@{ALLOWED_EMAIL_DOMAIN}."
            )
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        user.save()                      # post_save signal creates the Profile

        profile = user.profile
        profile.role = self.cleaned_data["role"]
        profile.department = self.cleaned_data["department"]
        profile.phone = self.cleaned_data["phone"]
        profile.id_card_photo = self.cleaned_data["id_card_photo"]
        profile.id_card_uploaded_at = timezone.now()
        profile.save()
        return user


class IDCardForm(forms.ModelForm):
    """For existing users who must upload (or replace) their ID card."""

    class Meta:
        model = Profile
        fields = ["id_card_photo"]
        labels = {"id_card_photo": "ID card photo"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["id_card_photo"].required = True
        self.fields["id_card_photo"].help_text = "JPG or PNG, maximum 2 MB."
        # Plain file input (no "Currently: ... Clear" widget): the photo cannot be removed, only replaced.
        self.fields["id_card_photo"].widget = forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png"})

    def clean_id_card_photo(self):
        return validate_id_card_photo(self.cleaned_data.get("id_card_photo"))


class ProfileEditForm(forms.ModelForm):
    """Lab administrator / superuser: edit their own account and profile details.
    Username and role are shown on the page but can't be changed here."""

    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, required=False, label="Last name")
    email = forms.EmailField(label="Email")

    class Meta:
        model = Profile
        fields = ["first_name", "last_name", "email", "department", "phone"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.fields["first_name"].initial = user.first_name
        self.fields["last_name"].initial = user.last_name
        self.fields["email"].initial = user.email

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        clash = User.objects.filter(email__iexact=email).exclude(pk=self.instance.user_id)
        if clash.exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email

    def save(self, commit=True):
        profile = super().save(commit=False)
        user = profile.user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            profile.save()
        return profile


class AdminProfileForm(forms.ModelForm):
    """The extra, administrator-only details (staff ID, designation, lab in charge ...)."""

    class Meta:
        model = AdminProfile
        fields = ["staff_id", "designation", "lab_in_charge", "office_phone", "joined_on"]
        widgets = {
            "joined_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
        labels = {"staff_id": "Staff ID", "joined_on": "Joined on"}

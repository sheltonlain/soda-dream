from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class SodaDreamUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # Superusers are admins; is_staff then follows from the role in User.save().
        extra_fields.setdefault("role", User.Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        EMPLOYEE = "employee", "Employee"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER)

    objects = SodaDreamUserManager()

    def save(self, *args, **kwargs):
        # Only admins may open Django admin, with full rights there. Both flags are
        # derived from role and never set directly.
        is_admin = self.role == self.Role.ADMIN
        self.is_staff = is_admin
        self.is_superuser = is_admin
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "role" in update_fields:
            kwargs["update_fields"] = {*update_fields, "is_staff", "is_superuser"}
        super().save(*args, **kwargs)

    @property
    def is_employee_or_admin(self):
        return self.role in {self.Role.EMPLOYEE, self.Role.ADMIN}

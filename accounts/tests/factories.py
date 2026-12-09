import factory
from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts.models import RewardsAccount

User = get_user_model()

TEST_PASSWORD = "test-pass-123"


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.LazyAttribute(lambda u: f"{u.username}@example.com")
    first_name = factory.Faker("first_name")
    last_name = factory.Faker("last_name")
    role = User.Role.CUSTOMER
    password = factory.PostGenerationMethodCall("set_password", TEST_PASSWORD)

    @factory.post_generation
    def save_password(obj, create, extracted, **kwargs):
        if create:
            obj.save()


class EmployeeFactory(UserFactory):
    role = User.Role.EMPLOYEE


class AdminFactory(UserFactory):
    role = User.Role.ADMIN


class VerifiedCustomerFactory(UserFactory):
    """A customer whose phone is verified and linked to a rewards account."""

    phone = factory.Sequence(lambda n: f"806555{n:04d}")
    phone_verified_at = factory.LazyFunction(timezone.now)
    rewards_account = factory.RelatedFactory(
        "accounts.tests.factories.RewardsAccountFactory",
        factory_related_name="user",
        phone=factory.SelfAttribute("..phone"),
    )


class RewardsAccountFactory(factory.django.DjangoModelFactory):
    """A walk-in rewards account (no linked user) unless `user` is given."""

    class Meta:
        model = RewardsAccount

    phone = factory.Sequence(lambda n: f"806777{n:04d}")
    user = None

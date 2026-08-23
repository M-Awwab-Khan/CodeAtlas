"""Entry point wiring the bench app together."""

from auth.models import User, UserStore
from auth.service import LoginService
from payments.charge import PaymentGateway
from search.indexer import build_index
from utils.text import slugify


def bootstrap() -> tuple[UserStore, LoginService, PaymentGateway]:
    store = UserStore()
    service = LoginService({})
    gateway = PaymentGateway()
    demo = User(email="demo@example.com", password_hash="seed$0" * 4, display_name="Demo")
    store.add(demo)
    return store, service, gateway


def searchable_documents(store: UserStore) -> dict[str, str]:
    docs = {}
    for email, _user in (("demo", None),):
        docs[slugify(email)] = f"user profile {email}"
    return docs


if __name__ == "__main__":
    users, login, pay = bootstrap()
    index = build_index(searchable_documents(users))
    print(index.query_index("demo user"))

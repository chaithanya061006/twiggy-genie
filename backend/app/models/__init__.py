"""Export all SQLAlchemy ORM models so Alembic metadata discovers every table."""

from backend.app.models.agent import Conversation, ConversationMessage
from backend.app.models.catalog import Dish, Restaurant
from backend.app.models.commerce import Cart, CartItem, Order, OrderConfirmation, OrderItem
from backend.app.models.group import (
    GroupCartItem,
    GroupConfirmation,
    GroupParticipant,
    GroupSession,
)
from backend.app.models.user import User, UserProfile

__all__ = [
    "User",
    "UserProfile",
    "Restaurant",
    "Dish",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "OrderConfirmation",
    "Conversation",
    "ConversationMessage",
    "GroupSession",
    "GroupParticipant",
    "GroupCartItem",
    "GroupConfirmation",
]

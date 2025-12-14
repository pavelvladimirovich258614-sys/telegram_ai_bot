"""User model for database operations."""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class User:
    """User data model."""
    user_id: int
    username: Optional[str] = None
    selected_model: Optional[str] = None
    temperature: float = 0.7
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        """Convert user to dictionary."""
        return {
            "user_id": self.user_id,
            "username": self.username,
            "selected_model": self.selected_model,
            "temperature": self.temperature,
            "created_at": self.created_at,
            "updated_at": self.updated_at
        }

    @classmethod
    def from_row(cls, row: tuple) -> "User":
        """Create User from database row."""
        return cls(
            user_id=row[0],
            username=row[1],
            selected_model=row[2],
            temperature=row[3],
            created_at=row[4],
            updated_at=row[5]
        )

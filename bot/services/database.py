"""Database service for user data and chat history."""
import sqlite3
import asyncio
import functools
import aiosqlite
from typing import Optional, List, Dict, Tuple, TypeVar, Callable, Any
from datetime import datetime
from loguru import logger

from bot.config import settings


# Type variable for generic return types
T = TypeVar('T')


def db_safe(default_value: Any = None, max_retries: int = 3):
    """
    Decorator for safe database operations.
    
    - Catches all sqlite3 errors (especially "database is locked")
    - Retries on lock errors with exponential backoff
    - Returns default_value on failure instead of crashing
    - Logs all errors for debugging
    
    Usage:
        @db_safe(default_value=[])
        async def get_users(self):
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            last_error = None
            
            for attempt in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                    
                except (sqlite3.OperationalError, aiosqlite.OperationalError) as e:
                    error_str = str(e).lower()
                    last_error = e
                    
                    # Database locked - retry with backoff
                    if "locked" in error_str or "busy" in error_str:
                        wait_time = 0.1 * (2 ** attempt)  # 0.1, 0.2, 0.4 seconds
                        logger.warning(
                            f"Database locked in {func.__name__}, "
                            f"retry {attempt + 1}/{max_retries} in {wait_time}s"
                        )
                        await asyncio.sleep(wait_time)
                        continue
                    
                    # Other operational error - log and return default
                    logger.error(
                        f"Database operational error in {func.__name__}: {e}"
                    )
                    return default_value
                    
                except (sqlite3.Error, aiosqlite.Error) as e:
                    logger.error(
                        f"Database error in {func.__name__}: {type(e).__name__}: {e}"
                    )
                    return default_value
                    
                except Exception as e:
                    # Unexpected error - log but don't crash
                    logger.error(
                        f"Unexpected error in {func.__name__}: {type(e).__name__}: {e}"
                    )
                    return default_value
            
            # All retries exhausted
            logger.error(
                f"Database operation {func.__name__} failed after {max_retries} retries. "
                f"Last error: {last_error}"
            )
            return default_value
            
        return wrapper
    return decorator


class DatabaseService:
    """Service for database operations."""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or settings.DATABASE_PATH

    async def _migrate_users_table(self, db: aiosqlite.Connection) -> None:
        """Add new columns to users table if they don't exist."""
        # Get existing columns
        cursor = await db.execute("PRAGMA table_info(users)")
        columns = {row[1] for row in await cursor.fetchall()}

        # Add missing columns
        migrations = [
            ("full_name", "TEXT"),
            ("is_active", "INTEGER DEFAULT 1"),
            ("is_banned", "INTEGER DEFAULT 0"),
        ]

        for col_name, col_type in migrations:
            if col_name not in columns:
                try:
                    await db.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
                    logger.info(f"Added column '{col_name}' to users table")
                except Exception as e:
                    logger.debug(f"Column '{col_name}' might already exist: {e}")

    async def init_db(self) -> None:
        """Initialize database tables."""
        async with aiosqlite.connect(self.db_path) as db:
            # Users table with is_active and is_banned fields
            await db.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    selected_model TEXT,
                    temperature REAL DEFAULT 0.7,
                    is_active INTEGER DEFAULT 1,
                    is_banned INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Migration: Add new columns if they don't exist
            await self._migrate_users_table(db)

            # Chat history table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS chat_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    model TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            """)

            # Statistics table
            await db.execute("""
                CREATE TABLE IF NOT EXISTS usage_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    model TEXT,
                    tokens_used INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            """)

            # Create indexes
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_history_user
                ON chat_history (user_id, created_at DESC)
            """)

            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_stats_user
                ON usage_stats (user_id, created_at DESC)
            """)

            # Index for active users (for broadcast)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_users_active
                ON users (is_active, is_banned)
            """)

            await db.commit()
            logger.info("Database initialized successfully")

    # User operations
    @db_safe(default_value={"user_id": 0, "username": None, "full_name": None, "selected_model": None, "temperature": 0.7, "is_active": True, "is_banned": False})
    async def get_or_create_user(
        self,
        user_id: int,
        username: str = None,
        full_name: str = None
    ) -> dict:
        """Get user or create if not exists."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT user_id, username, full_name, selected_model, temperature, is_active, is_banned FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()

            if row:
                # Update username/full_name if changed
                if (username and username != row[1]) or (full_name and full_name != row[2]):
                    await db.execute(
                        "UPDATE users SET username = ?, full_name = ?, updated_at = ? WHERE user_id = ?",
                        (username or row[1], full_name or row[2], datetime.now(), user_id)
                    )
                    await db.commit()

                return {
                    "user_id": row[0],
                    "username": username or row[1],
                    "full_name": full_name or row[2],
                    "selected_model": row[3],
                    "temperature": row[4],
                    "is_active": bool(row[5]),
                    "is_banned": bool(row[6])
                }

            # Create new user
            await db.execute(
                "INSERT INTO users (user_id, username, full_name) VALUES (?, ?, ?)",
                (user_id, username, full_name)
            )
            await db.commit()

            return {
                "user_id": user_id,
                "username": username,
                "full_name": full_name,
                "selected_model": None,
                "temperature": 0.7,
                "is_active": True,
                "is_banned": False
            }

    @db_safe(default_value=False)
    async def is_user_banned(self, user_id: int) -> bool:
        """Check if user is banned."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT is_banned FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            return bool(row[0]) if row else False

    @db_safe(default_value=False)
    async def set_user_banned(self, user_id: int, is_banned: bool) -> bool:
        """Set user banned status. Returns True if user exists."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "UPDATE users SET is_banned = ?, updated_at = ? WHERE user_id = ?",
                (1 if is_banned else 0, datetime.now(), user_id)
            )
            await db.commit()
            return cursor.rowcount > 0

    @db_safe(default_value=None)
    async def set_user_active(self, user_id: int, is_active: bool) -> None:
        """Set user active status (for broadcast tracking)."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET is_active = ?, updated_at = ? WHERE user_id = ?",
                (1 if is_active else 0, datetime.now(), user_id)
            )
            await db.commit()

    @db_safe(default_value=None)
    async def get_user_model(self, user_id: int) -> Optional[str]:
        """Get user's selected model."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT selected_model FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            return row[0] if row else None

    @db_safe(default_value=None)
    async def set_user_model(self, user_id: int, model: str) -> None:
        """Set user's selected model."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO users (user_id, selected_model, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    selected_model = excluded.selected_model,
                    updated_at = excluded.updated_at
            """, (user_id, model, datetime.now()))
            await db.commit()

    @db_safe(default_value=0.7)
    async def get_user_temperature(self, user_id: int) -> float:
        """Get user's temperature setting."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT temperature FROM users WHERE user_id = ?",
                (user_id,)
            )
            row = await cursor.fetchone()
            return row[0] if row else 0.7

    @db_safe(default_value=None)
    async def set_user_temperature(self, user_id: int, temperature: float) -> None:
        """Set user's temperature setting."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO users (user_id, temperature, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    temperature = excluded.temperature,
                    updated_at = excluded.updated_at
            """, (user_id, temperature, datetime.now()))
            await db.commit()

    # ============== ADMIN METHODS ==============

    @db_safe(default_value=[])
    async def get_all_users(
        self,
        only_active: bool = False,
        exclude_banned: bool = False
    ) -> List[Dict]:
        """Get all users for admin panel."""
        async with aiosqlite.connect(self.db_path) as db:
            query = "SELECT user_id, username, full_name, is_active, is_banned, created_at FROM users WHERE 1=1"
            params = []

            if only_active:
                query += " AND is_active = 1"
            if exclude_banned:
                query += " AND is_banned = 0"

            query += " ORDER BY created_at DESC"

            cursor = await db.execute(query, params)
            rows = await cursor.fetchall()

            return [
                {
                    "user_id": row[0],
                    "username": row[1],
                    "full_name": row[2],
                    "is_active": bool(row[3]),
                    "is_banned": bool(row[4]),
                    "created_at": row[5]
                }
                for row in rows
            ]

    @db_safe(default_value=[])
    async def get_active_user_ids(self) -> List[int]:
        """Get list of active, non-banned user IDs for broadcast."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT user_id FROM users WHERE is_active = 1 AND is_banned = 0"
            )
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

    @db_safe(default_value={"total": 0, "active": 0, "banned": 0, "inactive": 0})
    async def get_users_count(self) -> Dict[str, int]:
        """Get user counts for admin stats."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM users")
            total = (await cursor.fetchone())[0]

            cursor = await db.execute("SELECT COUNT(*) FROM users WHERE is_active = 1")
            active = (await cursor.fetchone())[0]

            cursor = await db.execute("SELECT COUNT(*) FROM users WHERE is_banned = 1")
            banned = (await cursor.fetchone())[0]

            return {
                "total": total,
                "active": active,
                "banned": banned,
                "inactive": total - active
            }

    # Chat history operations
    @db_safe(default_value=None)
    async def add_message(
        self,
        user_id: int,
        role: str,
        content: str,
        model: str = None
    ) -> None:
        """Add message to chat history."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO chat_history (user_id, role, content, model) VALUES (?, ?, ?, ?)",
                (user_id, role, content, model)
            )
            await db.commit()

    @db_safe(default_value=[])
    async def get_chat_history(
        self,
        user_id: int,
        limit: int = 10
    ) -> List[Dict[str, str]]:
        """Get user's chat history."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                SELECT role, content FROM chat_history
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            """, (user_id, limit))
            rows = await cursor.fetchall()
            # Return in correct order (oldest to newest)
            return [{"role": row[0], "content": row[1]} for row in reversed(rows)]

    @db_safe(default_value=0)
    async def clear_history(self, user_id: int) -> int:
        """Clear user's chat history. Returns number of deleted messages."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT COUNT(*) FROM chat_history WHERE user_id = ?",
                (user_id,)
            )
            count = (await cursor.fetchone())[0]

            await db.execute(
                "DELETE FROM chat_history WHERE user_id = ?",
                (user_id,)
            )
            await db.commit()
            return count

    # Statistics operations
    @db_safe(default_value=None)
    async def add_usage_stat(
        self,
        user_id: int,
        model: str,
        tokens_used: int = 0
    ) -> None:
        """Add usage statistics entry."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO usage_stats (user_id, model, tokens_used) VALUES (?, ?, ?)",
                (user_id, model, tokens_used)
            )
            await db.commit()

    @db_safe(default_value={"total_messages": 0, "total_requests": 0, "model_usage": {}})
    async def get_user_stats(self, user_id: int) -> dict:
        """Get user's usage statistics."""
        async with aiosqlite.connect(self.db_path) as db:
            # Total messages
            cursor = await db.execute(
                "SELECT COUNT(*) FROM chat_history WHERE user_id = ?",
                (user_id,)
            )
            total_messages = (await cursor.fetchone())[0]

            # Messages by model
            cursor = await db.execute("""
                SELECT model, COUNT(*) as count FROM usage_stats
                WHERE user_id = ? AND model IS NOT NULL
                GROUP BY model
                ORDER BY count DESC
            """, (user_id,))
            model_usage = await cursor.fetchall()

            # Total API calls
            cursor = await db.execute(
                "SELECT COUNT(*) FROM usage_stats WHERE user_id = ?",
                (user_id,)
            )
            total_requests = (await cursor.fetchone())[0]

            return {
                "total_messages": total_messages,
                "total_requests": total_requests,
                "model_usage": {row[0]: row[1] for row in model_usage if row[0]}
            }

    @db_safe(default_value={"total_users": 0, "total_messages": 0, "popular_models": {}})
    async def get_global_stats(self) -> dict:
        """Get global statistics (admin only)."""
        async with aiosqlite.connect(self.db_path) as db:
            # Total users
            cursor = await db.execute("SELECT COUNT(*) FROM users")
            total_users = (await cursor.fetchone())[0]

            # Total messages
            cursor = await db.execute("SELECT COUNT(*) FROM chat_history")
            total_messages = (await cursor.fetchone())[0]

            # Most popular models
            cursor = await db.execute("""
                SELECT model, COUNT(*) as count FROM usage_stats
                WHERE model IS NOT NULL
                GROUP BY model
                ORDER BY count DESC
                LIMIT 5
            """)
            popular_models = await cursor.fetchall()

            return {
                "total_users": total_users,
                "total_messages": total_messages,
                "popular_models": {row[0]: row[1] for row in popular_models if row[0]}
            }


# Global instance
db_service = DatabaseService()

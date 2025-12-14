"""FSM states for the bot."""
from aiogram.fsm.state import State, StatesGroup


class ChatStates(StatesGroup):
    """Chat conversation states."""
    waiting_for_message = State()
    selecting_model = State()
    confirming_action = State()


class SettingsStates(StatesGroup):
    """Settings states."""
    editing_temperature = State()
    editing_max_tokens = State()


class AdminStates(StatesGroup):
    """Admin states."""
    broadcasting = State()
    waiting_broadcast_message = State()

from aiogram.fsm.state import State, StatesGroup


class OnboardingStates(StatesGroup):
    waiting_name = State()
    waiting_role = State()


class DialogStates(StatesGroup):
    active = State()

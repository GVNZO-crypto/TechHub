from aiogram import Dispatcher
from . import start, catalog, cart, orders, search, vip, referral, admin, background


def register_all(dp: Dispatcher):
    for module in [start, catalog, cart, orders, search, vip, referral, admin]:
        module.register(dp)

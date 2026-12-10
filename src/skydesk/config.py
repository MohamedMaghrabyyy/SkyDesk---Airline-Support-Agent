"""Loads the values from .env into the environment.

Import this first in the app and in every script:  import skydesk.config
After that, read values with os.environ["NAME"].
"""
from dotenv import load_dotenv

load_dotenv()

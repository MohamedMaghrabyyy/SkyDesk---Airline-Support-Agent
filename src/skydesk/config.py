"""Loads the values from .env into the environment and turns on logging.

Import this first in the app and in every script:  import skydesk.config
After that, read values with os.environ["NAME"].
Never log API keys or passwords.
"""
import logging

from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

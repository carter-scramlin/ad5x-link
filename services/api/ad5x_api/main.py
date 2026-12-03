"""Stable deployment entry point: services.api.ad5x_api.main:app."""
from services.api.app import app, create_app

__all__ = ['app', 'create_app']

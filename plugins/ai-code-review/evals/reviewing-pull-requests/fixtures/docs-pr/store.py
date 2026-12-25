"""Workspace state."""


class Store:
    def __init__(self):
        self.preview = {}

    def preview_ready(self):
        return bool(self.preview)

    def publish(self, vault):
        return len(self.preview)

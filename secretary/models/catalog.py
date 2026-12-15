"""Forward model catalog requests to the Corps connection owner."""


def list_models(settings, data):
    saved = {name: settings.value[name] for name in ("endpoint", "key") if name in settings.value}
    if data.get("credentialSource") == "environment":
        import os
        from secretary.models.credentials import api_key_environment
        if not data.get("connectionId"):
            saved["environmentKey"] = os.environ.get(api_key_environment(data.get("endpoint")), "")
    return settings.connections.catalog(data, saved)

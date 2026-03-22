"""FeelFit MCP Server - Multi-account body composition data from FeelFit smart scales."""

import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from feelfit_client import FeelFitClient

mcp = FastMCP("feelfit-mcp", instructions=(
    "FeelFit MCP server for accessing body composition data from FeelFit smart scales. "
    "Supports multiple accounts. Use list_accounts to see configured accounts, "
    "then query measurements, devices, goals, and profiles by email."
))

# Global account registry
clients: dict[str, FeelFitClient] = {}


def load_config() -> list[dict[str, str]]:
    """Load accounts from config file."""
    config_path = (
        os.environ.get("FEELFIT_CONFIG")
        or (sys.argv[sys.argv.index("--config") + 1] if "--config" in sys.argv else None)
        or str(Path.home() / ".config" / "feelfit-mcp" / "config.json")
    )
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Config not found at {path}. Create it with:\n"
            '{"accounts": [{"email": "user@example.com", "password": "your_password"}]}'
        )
    with open(path) as f:
        data = json.load(f)
    accounts = data.get("accounts", [])
    if not accounts:
        raise ValueError("No accounts configured in config file")
    return accounts


def init_clients() -> None:
    """Initialize clients from config."""
    accounts = load_config()
    for acc in accounts:
        email = acc["email"]
        password = acc["password"]
        clients[email] = FeelFitClient(email, password)


def _resolve_email(email: str | None) -> FeelFitClient:
    """Resolve email to client. If only one account, use it by default."""
    if not clients:
        raise ValueError("No accounts configured")
    if email:
        if email not in clients:
            raise ValueError(f"Account '{email}' not found. Available: {list(clients.keys())}")
        return clients[email]
    if len(clients) == 1:
        return next(iter(clients.values()))
    raise ValueError(f"Multiple accounts configured, specify email. Available: {list(clients.keys())}")


def _format_measurement(m: dict[str, Any]) -> dict[str, Any]:
    """Extract key metrics from a raw measurement."""
    return {
        "fecha": m.get("time_stamp"),
        "peso_kg": m.get("weight"),
        "grasa_corporal_%": m.get("bodyfat"),
        "imc": m.get("bmi"),
        "masa_muscular_kg": m.get("muscle"),
        "masa_osea_kg": m.get("bone"),
        "agua_corporal_%": m.get("water"),
        "proteina_%": m.get("protein"),
        "grasa_subcutanea_%": m.get("subfat"),
        "grasa_visceral": m.get("visfat"),
        "metabolismo_basal_kcal": m.get("bmr"),
        "edad_corporal": m.get("bodyage"),
        "masa_libre_grasa_kg": m.get("fat_free_weight"),
        "puntuacion": m.get("score"),
        "frecuencia_cardiaca": m.get("heart_rate"),
    }


@mcp.tool()
async def list_accounts() -> str:
    """List all configured FeelFit accounts and their authentication status."""
    if not clients:
        return "No accounts configured"
    result = []
    for c in clients.values():
        result.append(c.summary())
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
async def login(email: str | None = None) -> str:
    """Authenticate a FeelFit account. If email is omitted and only one account exists, uses that one.

    Args:
        email: Account email to authenticate. Optional if only one account is configured.
    """
    if email is None and clients:
        results = []
        for c in clients.values():
            try:
                await c.login()
                results.append(f"{c.email}: OK (user_id={c._user_id})")
            except Exception as e:
                results.append(f"{c.email}: ERROR - {e}")
        return "\n".join(results)

    client = _resolve_email(email)
    data = await client.login()
    user = data.get("user_info", {})
    return json.dumps({
        "status": "ok",
        "email": client.email,
        "user_id": client._user_id,
        "account_name": user.get("account_name", ""),
    }, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_profile(email: str | None = None) -> str:
    """Get the user profile for a FeelFit account.

    Args:
        email: Account email. Optional if only one account is configured.
    """
    client = _resolve_email(email)
    data = await client.get_profile()
    return json.dumps(data, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_measurements(email: str | None = None) -> str:
    """Get body composition measurements from a FeelFit account.
    Returns weight, body fat, BMI, muscle mass, bone mass, water, protein,
    visceral fat, metabolic rate, body age, and health score.

    Args:
        email: Account email. Optional if only one account is configured.
    """
    client = _resolve_email(email)
    data = await client.get_measurements()
    measurements = data.get("measurements", [])
    if not measurements:
        return json.dumps({"message": "No measurements found", "email": client.email})
    formatted = [_format_measurement(m) for m in measurements]
    return json.dumps({
        "email": client.email,
        "total": len(formatted),
        "measurements": formatted,
    }, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_latest_measurement(email: str | None = None) -> str:
    """Get only the most recent body composition measurement.

    Args:
        email: Account email. Optional if only one account is configured.
    """
    client = _resolve_email(email)
    data = await client.get_measurements()
    measurements = data.get("measurements", [])
    if not measurements:
        return json.dumps({"message": "No measurements found", "email": client.email})
    latest = measurements[-1]
    return json.dumps({
        "email": client.email,
        **_format_measurement(latest),
    }, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_devices(email: str | None = None) -> str:
    """List devices (smart scales) bound to a FeelFit account.

    Args:
        email: Account email. Optional if only one account is configured.
    """
    client = _resolve_email(email)
    data = await client.get_devices()
    devices = data.get("device_binds", [])
    models = data.get("device_models", [])
    result = []
    model_map = {m.get("internal_model"): m for m in models}
    for d in devices:
        model = model_map.get(d.get("internal_model"), {})
        brand = model.get("brand_info", {})
        result.append({
            "mac": d.get("mac"),
            "scale_name": d.get("scale_name"),
            "internal_model": d.get("internal_model"),
            "model": model.get("model", ""),
            "brand": brand.get("brand_name", ""),
            "wifi": d.get("wifi_name", ""),
        })
    return json.dumps({"email": client.email, "devices": result}, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_goals(email: str | None = None) -> str:
    """Get health goals for a FeelFit account.

    Args:
        email: Account email. Optional if only one account is configured.
    """
    client = _resolve_email(email)
    data = await client.get_goals()
    goals = data.get("goals", [])
    return json.dumps({"email": client.email, "goals": goals}, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_all_data(email: str | None = None) -> str:
    """Get complete data dump: profile, measurements, devices, and goals.

    Args:
        email: Account email. Optional if only one account is configured.
    """
    client = _resolve_email(email)
    profile = await client.get_profile()
    measurements_data = await client.get_measurements()
    devices_data = await client.get_devices()
    goals_data = await client.get_goals()

    measurements = measurements_data.get("measurements", [])
    formatted = [_format_measurement(m) for m in measurements]

    return json.dumps({
        "email": client.email,
        "profile": profile,
        "measurements": formatted,
        "devices": devices_data.get("device_binds", []),
        "goals": goals_data.get("goals", []),
    }, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    init_clients()
    mcp.run(transport="stdio")

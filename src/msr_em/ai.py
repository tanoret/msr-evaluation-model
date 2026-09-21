from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Literal

from .models import PlantDesignPackage

Provider = Literal["openai", "anthropic"]


def default_provider_model(provider: Provider) -> str:
    if provider == "openai":
        return "gpt-5"
    return "claude-sonnet-4-20250514"


def package_review_prompt(package: PlantDesignPackage, focus: str = "overall") -> str:
    component_lines = "\n".join(
        f"- {component.tag} | {component.kind} | {component.name} | {component.zone}" for component in package.components[:20]
    )
    trip_lines = "\n".join(f"- {trip.tag} | {trip.name} | {trip.cause_logic}" for trip in package.trips[:10])
    loop_lines = "\n".join(f"- {loop.tag} | {loop.name} | {loop.objective}" for loop in package.control_loops[:10])
    assumption_lines = "\n".join(f"- {item}" for item in package.design_assumptions[:10])

    return (
        "Review the following autonomous molten-salt reactor design package. "
        f"Primary review focus: {focus}.\n\n"
        f"Architecture summary:\n{package.architecture_summary}\n\n"
        f"Scope summary:\n{json.dumps(package.scope_summary, indent=2)}\n\n"
        f"Representative components:\n{component_lines}\n\n"
        f"Control loops:\n{loop_lines}\n\n"
        f"Trips and protections:\n{trip_lines}\n\n"
        f"Design assumptions:\n{assumption_lines}\n\n"
        "Return a concise engineering review with these sections: strengths, missing details, risks, and next actions. "
        "Do not rewrite the whole package. Flag any places where generated setpoints or assumptions should be validated."
    )


def local_fallback_review(package: PlantDesignPackage, focus: str = "overall") -> str:
    missing_placeholders = []
    for loop in package.control_loops:
        for setpoint in loop.setpoints:
            if setpoint.status == "placeholder":
                missing_placeholders.append(f"{loop.tag}:{setpoint.name}")
    for trip in package.trips:
        for setpoint in trip.setpoints:
            if setpoint.status == "placeholder":
                missing_placeholders.append(f"{trip.tag}:{setpoint.name}")

    drain_capable = any(component.kind == "drain_tank" for component in package.components)
    thermal_monitoring = any(inst.measured_variable == "fuel_salt_temperature" for inst in package.instruments)
    redox_monitoring = any(inst.measured_variable == "redox_potential" for inst in package.instruments)

    strengths = [
        "The package includes a controlled baseline with systems, components, interfaces, instrumentation, controls, trips, and operating modes.",
        "The design explicitly separates normal control functions from protective actuation logic.",
    ]
    if drain_capable:
        strengths.append("A drain-capable shutdown path is included and tied into the trip logic and simulation defaults.")
    if thermal_monitoring:
        strengths.append("Critical thermal measurements are present and marked safety-significant.")

    risks = []
    if not redox_monitoring:
        risks.append("Chemistry and redox monitoring are absent even though molten-salt compatibility depends on them.")
    if missing_placeholders:
        risks.append("Some generated setpoints still need project-specific validation: " + ", ".join(missing_placeholders[:8]))
    if not any(component.kind == "containment" for component in package.components):
        risks.append("Functional containment boundary is not explicitly represented.")

    actions = [
        "Validate all placeholder and generated-estimate setpoints against the detailed plant basis and selected salt / materials data.",
        "Review the generated P&ID against the specific maintenance, penetration, and shielding layout intended for the selected configuration.",
        "Expand verification and validation cases so each protective trip is exercised by at least one transient in the simulation lab.",
    ]
    if focus != "overall":
        actions.insert(0, f"Perform a focused follow-up review on {focus} after the baseline package is accepted.")

    lines = [
        f"Engineering review focus: {focus}",
        "",
        "Strengths:",
        *[f"- {item}" for item in strengths],
        "",
        "Missing details:",
        *[
            f"- {item}"
            for item in (
                ["No major structural gaps detected in the synthesized baseline."]
                if not missing_placeholders
                else ["Project-specific validation is still needed for placeholder setpoints and assumptions."]
            )
        ],
        "",
        "Risks:",
        *[f"- {item}" for item in (risks or ["No immediate critical modeling gap detected in the baseline package."])],
        "",
        "Next actions:",
        *[f"- {item}" for item in actions],
    ]
    return "\n".join(lines)


def _extract_openai_text(response: dict) -> str:
    if isinstance(response.get("output_text"), str) and response["output_text"].strip():
        return response["output_text"].strip()
    texts: list[str] = []
    for item in response.get("output", []):
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []):
            if isinstance(content, dict) and content.get("type") == "output_text":
                text = content.get("text", "")
                if text:
                    texts.append(text)
    return "\n\n".join(texts).strip()


def _extract_anthropic_text(response: dict) -> str:
    texts: list[str] = []
    for item in response.get("content", []):
        if isinstance(item, dict) and item.get("type") == "text":
            text = item.get("text", "")
            if text:
                texts.append(text)
    return "\n\n".join(texts).strip()


def _http_post_json(url: str, headers: dict[str, str], payload: dict) -> dict:
    request = urllib.request.Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        body = response.read().decode("utf-8")
        return json.loads(body)


def run_provider_review(
    package: PlantDesignPackage,
    provider: Provider,
    api_key: str,
    model: str | None = None,
    focus: str = "overall",
) -> str:
    if not api_key.strip():
        raise ValueError("API key is required for provider-backed review.")

    selected_model = model or default_provider_model(provider)
    prompt = package_review_prompt(package, focus=focus)

    if provider == "openai":
        payload = {
            "model": selected_model,
            "input": [
                {
                    "role": "developer",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "You are a nuclear-systems design reviewer. Be crisp, specific, and conservative about claims.",
                        }
                    ],
                },
                {"role": "user", "content": [{"type": "input_text", "text": prompt}]},
            ],
            "max_output_tokens": 1600,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        response = _http_post_json("https://api.openai.com/v1/responses", headers, payload)
        text = _extract_openai_text(response)
        if not text:
            raise RuntimeError("OpenAI returned no text output.")
        return text

    payload = {
        "model": selected_model,
        "max_tokens": 1600,
        "system": "You are a nuclear-systems design reviewer. Be crisp, specific, and conservative about claims.",
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    response = _http_post_json("https://api.anthropic.com/v1/messages", headers, payload)
    text = _extract_anthropic_text(response)
    if not text:
        raise RuntimeError("Anthropic returned no text output.")
    return text


def provider_key_from_env(provider: Provider) -> str:
    env_name = "OPENAI_API_KEY" if provider == "openai" else "ANTHROPIC_API_KEY"
    return os.getenv(env_name, "")


def explain_provider_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body = exc.read().decode("utf-8")
        except Exception:
            body = ""
        return f"Provider request failed with HTTP {exc.code}. {body}".strip()
    if isinstance(exc, urllib.error.URLError):
        return f"Provider request failed: {exc.reason}"
    return str(exc)

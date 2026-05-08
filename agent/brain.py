# agent/brain.py — Cerebro del agente Tampa
# Generado por AgentKit

"""
Conecta con el proveedor de IA configurado en .env (AI_PROVIDER).

  AI_PROVIDER=deepseek  → DeepSeek API (más barato, compatible OpenAI)
  AI_PROVIDER=claude    → Anthropic Claude API (con prompt caching)

Optimizaciones activas:
  - Caché en memoria del prompts.yaml (se lee una sola vez por proceso)
  - Contexto de documentos reducido (5 fragmentos × 600 chars)
  - Historial reducido (últimos 10 mensajes)
  - Prompt caching de Anthropic cuando AI_PROVIDER=claude
"""

import os
import yaml
import logging
from dotenv import load_dotenv
from agent.tools import buscar_en_knowledge

load_dotenv()
logger = logging.getLogger("agentkit")

AI_PROVIDER = os.getenv("AI_PROVIDER", "deepseek").lower()

# ── Inicializar cliente según proveedor ──────────────────────────────────────
if AI_PROVIDER == "claude":
    from anthropic import AsyncAnthropic
    _client_claude = AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    _client_deepseek = None
else:
    from openai import AsyncOpenAI
    _client_deepseek = AsyncOpenAI(
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url="https://api.deepseek.com",
    )
    _client_claude = None

# Modelo a usar según proveedor
MODELO = {
    "deepseek": os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
    "claude": os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6"),
}.get(AI_PROVIDER, "deepseek-chat")

# Caché en memoria del archivo de configuración
_config_cache: dict | None = None


def _cargar_config() -> dict:
    """Lee prompts.yaml una sola vez y lo guarda en memoria."""
    global _config_cache
    if _config_cache is None:
        try:
            with open("config/prompts.yaml", "r", encoding="utf-8") as f:
                _config_cache = yaml.safe_load(f) or {}
        except FileNotFoundError:
            logger.error("config/prompts.yaml no encontrado")
            _config_cache = {}
    return _config_cache


def cargar_system_prompt() -> str:
    return _cargar_config().get(
        "system_prompt",
        "Eres Tampa, asistente de Crew Scheduling AVC de Tampa Cargo. Responde siempre en español."
    )


def obtener_mensaje_error() -> str:
    return _cargar_config().get(
        "error_message",
        "Lo siento, estoy teniendo problemas técnicos. Llama a Programación: +57 313 4775489."
    )


def obtener_mensaje_fallback() -> str:
    return _cargar_config().get(
        "fallback_message",
        "Disculpa, no entendí tu consulta. ¿Podrías reformularla?"
    )


# ── Generadores por proveedor ────────────────────────────────────────────────

async def _responder_deepseek(system_prompt: str, contexto: str, mensajes: list[dict]) -> str:
    """Genera respuesta usando DeepSeek API (compatible con OpenAI)."""
    system_completo = system_prompt
    if contexto:
        system_completo += (
            "\n\n## Fragmentos de documentos oficiales encontrados para esta consulta\n"
            "INSTRUCCIÓN CRÍTICA: Responde EXCLUSIVAMENTE con la información que aparece en estos fragmentos. "
            "No agregues información que no esté aquí.\n\n"
            + contexto
        )
    else:
        system_completo += (
            "\n\n## Resultado de búsqueda en documentos\n"
            "No se encontraron fragmentos relevantes en los documentos para esta consulta. "
            "DEBES responder: 'No encuentro esa información en la documentación disponible. "
            "Te recomiendo contactar directamente a Programación de Tripulantes al +57 313 4775489 (24/7) "
            "o al Centro Integrado de Operaciones al +57 313 4775483 (24/7).'"
        )

    messages = [{"role": "system", "content": system_completo}] + mensajes

    response = await _client_deepseek.chat.completions.create(
        model=MODELO,
        messages=messages,
        max_tokens=800,
        temperature=0.7,
    )
    uso = response.usage
    logger.info(
        f"[DeepSeek] Tokens — entrada: {uso.prompt_tokens} | salida: {uso.completion_tokens}"
    )
    return response.choices[0].message.content


async def _responder_claude(system_prompt: str, contexto: str, mensajes: list[dict]) -> str:
    """Genera respuesta usando Anthropic Claude con prompt caching."""
    system_blocks = [
        {
            "type": "text",
            "text": system_prompt,
            "cache_control": {"type": "ephemeral"},  # cachea el prompt base (TTL 5 min)
        }
    ]
    if contexto:
        system_blocks.append({
            "type": "text",
            "text": (
                "## Fragmentos de documentos oficiales encontrados para esta consulta\n"
                "INSTRUCCIÓN CRÍTICA: Responde EXCLUSIVAMENTE con la información que aparece en estos fragmentos. "
                "No agregues información que no esté aquí.\n\n"
                + contexto
            ),
        })
    else:
        system_blocks.append({
            "type": "text",
            "text": (
                "## Resultado de búsqueda en documentos\n"
                "No se encontraron fragmentos relevantes en los documentos para esta consulta. "
                "DEBES responder: 'No encuentro esa información en la documentación disponible. "
                "Te recomiendo contactar directamente a Programación de Tripulantes al +57 313 4775489 (24/7) "
                "o al Centro Integrado de Operaciones al +57 313 4775483 (24/7).'"
            ),
        })

    response = await _client_claude.messages.create(
        model=MODELO,
        max_tokens=800,
        system=system_blocks,
        messages=mensajes,
    )
    uso = response.usage
    cache_read = getattr(uso, "cache_read_input_tokens", 0) or 0
    cache_write = getattr(uso, "cache_creation_input_tokens", 0) or 0
    logger.info(
        f"[Claude] Tokens — entrada: {uso.input_tokens} | salida: {uso.output_tokens} | "
        f"caché leído: {cache_read} | caché escrito: {cache_write}"
    )
    return response.content[0].text


# ── Función pública ──────────────────────────────────────────────────────────

async def generar_respuesta(mensaje: str, historial: list[dict]) -> str:
    """
    Genera una respuesta con el proveedor configurado en AI_PROVIDER.

    Args:
        mensaje: El mensaje nuevo del tripulante
        historial: Mensajes previos de la conversación

    Returns:
        Texto de respuesta
    """
    if not mensaje or len(mensaje.strip()) < 2:
        return obtener_mensaje_fallback()

    system_prompt = cargar_system_prompt()
    contexto = buscar_en_knowledge(mensaje)

    # Historial reducido a los últimos 10 mensajes
    mensajes = [
        {"role": m["role"], "content": m["content"]}
        for m in historial[-10:]
    ]
    mensajes.append({"role": "user", "content": mensaje})

    try:
        if AI_PROVIDER == "claude":
            return await _responder_claude(system_prompt, contexto, mensajes)
        else:
            return await _responder_deepseek(system_prompt, contexto, mensajes)

    except Exception as e:
        logger.error(f"Error {AI_PROVIDER} API: {e}")
        return obtener_mensaje_error()

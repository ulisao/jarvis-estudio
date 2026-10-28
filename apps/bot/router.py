"""Router interno del bot: comandos, callbacks de botones y mensajes sin comando.

Registro (desde cualquier módulo de `apps/bot/handlers/`, que se autodescubren)::

    from apps.bot.router import router

    @router.command("pendientes", "Leads a contactar")
    def pendientes(ctx):
        ctx.reply("...", buttons=[[Button("Ver", callback_data="lead:12:ver")]])

    @router.callback("lead:")            # prefijo de callback_data
    def lead_button(ctx):
        _, lead_id, accion = ctx.callback_data.split(":")
        ctx.answer("Listo")
        ctx.edit("Marcado como contactar")

    @router.message("voice")             # "text" (texto sin /comando), "voice", "audio", ...
    def audio(ctx): ...

`dispatch(update)` descarta todo lo que no venga del owner en su chat privado **sin responder**.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from django.conf import settings

from core.contracts.types import ButtonRows

from .telegram_api import OwnerBot

log = logging.getLogger(__name__)

Handler = Callable[["Context"], None]

# Tipos de mensaje que se reconocen (en orden) para `router.message(kind)`.
MESSAGE_KINDS = ("voice", "audio", "photo", "document", "location", "contact", "text")


@dataclass
class Incoming:
    """Lo relevante de un Update, ya parseado."""

    update_id: int | None
    chat_id: int | None
    kind: str  # "command", "callback", o uno de MESSAGE_KINDS; "" si no se reconoce
    message_id: int | None = None
    text: str = ""
    command: str = ""  # sin "/" ni "@bot", en minúsculas
    args: str = ""  # lo que sigue al comando
    callback_data: str = ""
    callback_query_id: str = ""
    message: dict[str, Any] = field(default_factory=dict)  # el Message crudo
    raw: dict[str, Any] = field(default_factory=dict)  # el Update crudo
    chat_type: str = ""  # "private", "group", ... ("" si no vino)
    from_id: int | None = None  # quién lo mandó (None si no vino)


def parse_update(update: dict[str, Any]) -> Incoming:
    update_id = update.get("update_id")
    cq = update.get("callback_query")
    if cq:
        message = cq.get("message") or {}
        chat = message.get("chat") or {}
        return Incoming(
            update_id,
            chat.get("id") or (cq.get("from") or {}).get("id"),
            "callback",
            message_id=message.get("message_id"),
            text=message.get("text", ""),
            callback_data=cq.get("data") or "",
            callback_query_id=str(cq.get("id", "")),
            message=message,
            raw=update,
            chat_type=str(chat.get("type") or ""),
            from_id=(cq.get("from") or {}).get("id"),
        )
    # Solo `message`: un `edited_message` (no está en allowed_updates) no vuelve a ejecutar nada.
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    text = message.get("text") or ""
    inc = Incoming(
        update_id,
        chat.get("id"),
        "",
        message_id=message.get("message_id"),
        text=text,
        message=message,
        raw=update,
        chat_type=str(chat.get("type") or ""),
        from_id=(message.get("from") or {}).get("id"),
    )
    if text.startswith("/"):
        head, _, rest = text.partition(" ")
        inc.kind = "command"
        inc.command = head[1:].split("@", 1)[0].lower()
        inc.args = rest.strip()
        return inc
    inc.kind = next((k for k in MESSAGE_KINDS if k in message), "")
    return inc


def is_owner(chat_id: Any) -> bool:
    owner = str(settings.TELEGRAM_OWNER_CHAT_ID or "").strip()
    return bool(owner) and chat_id is not None and str(chat_id) == owner


def from_owner(incoming: Incoming) -> bool:
    """Del owner en su chat privado con el bot: el chat es el del owner y es `private`, y
    quien lo manda (si viene `from`) es el owner. Un grupo o un tercero no pasan nunca."""
    if not is_owner(incoming.chat_id) or incoming.chat_type != "private":
        return False
    return incoming.from_id is None or is_owner(incoming.from_id)


class Context:
    """Lo que recibe cada handler: el `Incoming` y atajos para responder al owner."""

    def __init__(self, incoming: Incoming, bot: OwnerBot) -> None:
        self.incoming = incoming
        self.bot = bot
        self.answered = False

    # Atajos de lectura
    @property
    def text(self) -> str:
        return self.incoming.text

    @property
    def args(self) -> str:
        return self.incoming.args

    @property
    def callback_data(self) -> str:
        return self.incoming.callback_data

    # Respuestas (siempre al owner)
    def reply(self, text: str, buttons: ButtonRows | None = None) -> dict[str, Any]:
        return self.bot.send_message(text, buttons, silent=False)

    def edit(self, text: str, buttons: ButtonRows | None = None, *, plain: bool = False) -> Any:
        """Edita el mensaje del botón tocado (solo en callbacks). `plain=True`: sin Markdown
        (para reusar `self.text`, que viene sin escapes)."""
        if self.incoming.message_id is None:
            raise ValueError("no hay mensaje para editar")
        if plain:
            return self.bot.edit_message_text(self.incoming.message_id, text, buttons, plain=True)
        return self.bot.edit_message_text(self.incoming.message_id, text, buttons)

    def answer(self, text: str | None = None) -> Any:
        """Responde el callback (toast). Si el handler no lo llama, lo hace el router."""
        if not self.incoming.callback_query_id or self.answered:
            return None
        self.answered = True
        return self.bot.answer_callback_query(self.incoming.callback_query_id, text)


def fabrica_activa() -> bool:
    """9.T1: la Fábrica (/armar, /ig) está encendida. Se lee al despachar, no al importar."""
    return bool(getattr(settings, "FABRICA_ACTIVA", False))


FABRICA_APAGADA_TEXT = "La Fábrica está apagada"

Gate = Callable[[], bool]


@dataclass
class _Command:
    handler: Handler
    description: str
    enabled: Gate | None = None

    def is_enabled(self) -> bool:
        return self.enabled is None or self.enabled()


class Router:
    def __init__(self) -> None:
        self.commands: dict[str, _Command] = {}
        self.callbacks: list[tuple[str, Handler]] = []
        self.callback_gates: dict[str, Gate] = {}
        self.messages: dict[str, Handler] = {}

    # --- registro -------------------------------------------------------------
    def command(self, name: str, description: str = "", enabled: Gate | None = None) -> Callable[[Handler], Handler]:
        """`enabled`: predicado evaluado en cada despacho; si da False el comando se
        comporta como desconocido y no sale en `/help` (ver `active_commands`)."""
        name = name.lstrip("/").lower()

        def deco(fn: Handler) -> Handler:
            if name in self.commands:
                raise ValueError(f"comando /{name} ya registrado")
            self.commands[name] = _Command(fn, description, enabled)
            return fn

        return deco

    def callback(self, prefix: str, enabled: Gate | None = None) -> Callable[[Handler], Handler]:
        """Gana el prefijo más largo que matchee `callback_data`. Con `enabled` que da
        False, el botón (de un mensaje viejo) solo responde "La Fábrica está apagada"."""

        def deco(fn: Handler) -> Handler:
            if any(p == prefix for p, _ in self.callbacks):
                raise ValueError(f"callback {prefix!r} ya registrado")
            if enabled is not None:
                self.callback_gates[prefix] = enabled
            self.callbacks.append((prefix, fn))
            self.callbacks.sort(key=lambda item: len(item[0]), reverse=True)
            return fn

        return deco

    def message(self, kind: str) -> Callable[[Handler], Handler]:
        if kind not in MESSAGE_KINDS:
            raise ValueError(f"kind inválido {kind!r}; válidos: {MESSAGE_KINDS}")

        def deco(fn: Handler) -> Handler:
            if kind in self.messages:
                raise ValueError(f"mensaje {kind!r} ya registrado")
            self.messages[kind] = fn
            return fn

        return deco

    def active_commands(self) -> dict[str, _Command]:
        return {name: cmd for name, cmd in self.commands.items() if cmd.is_enabled()}

    # --- despacho -------------------------------------------------------------
    def dispatch(self, update: dict[str, Any], bot: OwnerBot | None = None) -> bool:
        """Despacha un Update. Devuelve False si se ignoró (otro chat / no reconocido)."""
        incoming = parse_update(update)
        if not from_owner(incoming):
            log.warning(
                "update %s de chat no autorizado %s (%s): ignorado",
                incoming.update_id, incoming.chat_id, incoming.chat_type or "sin tipo",
            )
            return False
        ctx = Context(incoming, bot or OwnerBot())
        if incoming.kind == "command":
            cmd = self.commands.get(incoming.command)
            if cmd is None or not cmd.is_enabled():
                ctx.reply(f"No conozco /{incoming.command}. Probá /help.")
                return True
            cmd.handler(ctx)
            return True
        if incoming.kind == "callback":
            match = next(((p, h) for p, h in self.callbacks if incoming.callback_data.startswith(p)), None)
            handler = match[1] if match else None
            gate = self.callback_gates.get(match[0]) if match else None
            try:
                if gate is not None and not gate():
                    ctx.answer(FABRICA_APAGADA_TEXT)
                elif handler is None:
                    log.info("callback sin handler: %r", incoming.callback_data)
                    ctx.answer("Acción no disponible")
                else:
                    handler(ctx)
            finally:
                ctx.answer()  # siempre cerrar el "cargando" del botón
            return True
        handler = self.messages.get(incoming.kind)
        if handler is None:
            if incoming.kind:
                ctx.reply("No sé qué hacer con eso todavía. Probá /help.")
                return True
            return False
        handler(ctx)
        return True


# Router global: los handlers de `apps/bot/handlers/` se registran acá.
router = Router()

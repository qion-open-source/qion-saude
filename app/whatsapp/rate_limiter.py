import asyncio
import time

_lock = asyncio.Lock()
_ultimo_envio: dict[str, float] = {}
_intervalo_base_ms: float = 20.0


async def throttle(numero_destino: str) -> None:
    async with _lock:
        agora = time.monotonic()
        intervalo = _intervalo_base_ms / 1000.0
        ultimo = _ultimo_envio.get(numero_destino, 0.0)
        espera = intervalo - (agora - ultimo)
        if espera > 0:
            await asyncio.sleep(espera)
        _ultimo_envio[numero_destino] = time.monotonic()

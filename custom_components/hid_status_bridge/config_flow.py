"""Connect to a bridge without storing credentials or following redirects."""

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow
from homeassistant.const import CONF_URL
from yarl import URL

from .coordinator import DOMAIN, client_for
from .snapshot import InvalidSnapshot


def normalize(value: str) -> str:
    try:
        url = URL(value)
        if (
            url.scheme in ("http", "https")
            and url.host
            and url.port
            and url.raw_user is None
            and url.raw_password is None
            and not any(c in value for c in "@?#\\")
            and url.path in ("", "/")
            and value.isprintable()
            and not any(c.isspace() for c in value)
        ):
            return str(url.origin()).rstrip("/")
    except ValueError, UnicodeError:
        pass
    raise InvalidSnapshot("invalid_url")


class BridgeFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return await self._form("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._form("reconfigure", user_input)

    async def _form(self, step, user_input):
        entry = self._get_reconfigure_entry() if step == "reconfigure" else None
        errors = {}
        if user_input:
            try:
                url = normalize(user_input[CONF_URL])
                sample = await client_for(self.hass, url).read()
                if entry and sample.bridge != entry.unique_id:
                    raise InvalidSnapshot("wrong_bridge")
            except InvalidSnapshot as err:
                errors["base"] = str(err)
            else:
                await self.async_set_unique_id(sample.bridge)
                data = {CONF_URL: url}
                if entry:
                    return self.async_update_reload_and_abort(entry, data_updates=data)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="HidStatusBridge", data=data)
        return self.async_show_form(
            step_id=step,
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_URL, default=entry.data[CONF_URL] if entry else ""
                    ): str
                }
            ),
        )

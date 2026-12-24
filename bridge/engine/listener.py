from foxglove.websocket import ServerListener

from bridge.simulation import SIM_STATE_TOPIC


class EngineListener(ServerListener):
    def __init__(self, controller):
        self._controller = controller

    def on_subscribe(self, client, channel):
        if channel.topic == SIM_STATE_TOPIC:
            self._controller.subscribe(client.id)

    def on_unsubscribe(self, client, channel):
        if channel.topic == SIM_STATE_TOPIC:
            self._controller.unsubscribe(client.id)

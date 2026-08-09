from channels.generic.websocket import AsyncJsonWebsocketConsumer


class RunConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.run_id = self.scope["url_route"]["kwargs"]["run_id"]
        await self.channel_layer.group_add(f"run_{self.run_id}", self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(f"run_{self.run_id}", self.channel_name)

    async def run_event(self, event):
        await self.send_json(
            {
                "type": event["event"],
                "run_id": event["run_id"],
                "status": event["status"],
            }
        )

    async def run_log(self, event):
        await self.send_json({"type": "run.log", "log": event["log"]})

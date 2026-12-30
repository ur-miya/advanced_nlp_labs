import asyncio
import os

from temporalio.client import Client


async def main() -> None:
    address = os.getenv("TEMPORAL_ADDRESS", "127.0.0.1:7233")
    client = await Client.connect(address, namespace=os.getenv("TEMPORAL_NAMESPACE", "default"))
    desc = await client.workflow_service.get_system_info(
        __import__("temporalio.api.workflowservice.v1", fromlist=["x"]).GetSystemInfoRequest()
    )
    print("connected:", address, "server_version:", desc.server_version)


if __name__ == "__main__":
    asyncio.run(main())
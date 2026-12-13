
import asyncio
import inspect
import os

from dotenv import load_dotenv
from sandcovery import AsyncSandcovery


async def main():
    # Load the project .env file explicitly.
    load_dotenv(override=True)

    api_key = os.getenv("SANDCOVERY_API_KEY", "").strip()

    if not api_key:
        print("ERROR: SANDCOVERY_API_KEY is missing from .env")
        return

    print("API key loaded:", True)
    print("API key format valid:", api_key.startswith("ak_"))
    print("API key length:", len(api_key))

    client = AsyncSandcovery(api_key=api_key)

    try:
        # Inspect the SDK's authenticated list method.
        list_method = client.sandboxes.list
        signature = inspect.signature(list_method)

        print("\nSandbox list method:", signature)

        required_parameters = [
            name
            for name, parameter in signature.parameters.items()
            if parameter.default is inspect.Parameter.empty
            and parameter.kind not in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            )
        ]

        if required_parameters:
            print(
                "Cannot safely call list endpoint yet."
                " Required parameters:",
                required_parameters,
            )
            return

        print("\nTesting authenticated sandbox-list request...")

        result = await list_method()

        print("Authentication/request successful.")
        print("Response type:", type(result).__name__)

        # Do not print credentials or the complete response.
        data = getattr(result, "data", None)

        if data is not None:
            print("Response data received:", True)
        else:
            print("Response received:", True)

    except Exception as error:
        print("\nSandcovery request failed.")
        print("Error type:", type(error).__name__)
        print("Error:", str(error))

    finally:
        await client.aclose()
        print("\nSDK client closed.")


if __name__ == "__main__":
    asyncio.run(main())

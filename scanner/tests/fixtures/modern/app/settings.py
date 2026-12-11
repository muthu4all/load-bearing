import json
import os

import boto3


class Settings:
    def __init__(self):
        self.region = os.environ.get("AWS_REGION", "eu-west-1")
        self._secrets = None

    def secrets(self):
        if self._secrets is None:
            client = boto3.client("secretsmanager", region_name=self.region)
            value = client.get_secret_value(SecretId=os.environ["ORDER_SERVICE_SECRET_ID"])
            self._secrets = json.loads(value["SecretString"])
        return self._secrets


settings = Settings()

from energy_intelligence.config.settings import settings

print("Environment:", settings.app_env)
print("Log level:", settings.log_level)
print("Storage provider:", settings.storage_provider)
print("Storage endpoint:", settings.storage_endpoint_url)
print("Storage region:", settings.storage_region)
print("Bronze bucket:", settings.bronze_bucket)
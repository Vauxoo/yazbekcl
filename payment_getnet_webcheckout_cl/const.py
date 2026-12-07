"""Constants for Getnet Chile Web Checkout API v2.4."""

PROVIDER_CODE = 'getnet'
TEST_API_BASE_URL = 'https://checkout.test.getnet.cl'
PRODUCTION_API_BASE_URL = 'https://checkout.getnet.cl'
DEFAULT_PAYMENT_METHOD_CODES = {'card'}
SUPPORTED_CURRENCIES = {'CLP'}
SENSITIVE_KEYS = {
    'auth', 'getnet_secret_key', 'secretkey', 'tranKey', 'trankey', 'nonce', 'signature',
}


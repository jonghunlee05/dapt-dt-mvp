class LLMError(RuntimeError):
    """Base error for provider and gateway failures."""


class LLMRetryableError(LLMError):
    """A transient provider error that can be retried."""


class ProviderUnavailableError(LLMRetryableError):
    pass


class ProviderRequestError(LLMError):
    pass


class ProviderConfigurationError(LLMError):
    pass


class UnsupportedProviderError(ProviderConfigurationError):
    pass


class ExternalProviderDisabledError(ProviderConfigurationError):
    pass


class ProviderCapabilityError(ProviderConfigurationError):
    pass


class CircuitOpenError(LLMRetryableError):
    pass


class StructuredOutputError(LLMError):
    pass

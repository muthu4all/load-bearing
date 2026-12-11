# Architecture

The order service sits behind the API gateway. Every call carries a request ID,
and traces go to the shared OpenTelemetry collector.

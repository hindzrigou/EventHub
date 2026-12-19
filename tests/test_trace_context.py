import unittest

from opentelemetry import context, trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

from shared.outbox import build_event_envelope
from booking.infrastructure.clients import _headers


class TraceContextTests(unittest.TestCase):
    def test_outbox_envelope_captures_trace_context(self):
        span_context = SpanContext(
            trace_id=0x1234567890ABCDEF1234567890ABCDEF,
            span_id=0x1234567890ABCDEF,
            is_remote=False,
            trace_flags=TraceFlags(TraceFlags.SAMPLED),
        )
        token = context.attach(
            trace.set_span_in_context(NonRecordingSpan(span_context))
        )
        try:
            envelope = build_event_envelope(
                event_type="OrderConfirmed",
                aggregate_type="Order",
                aggregate_id="order-1",
                data={},
            )
        finally:
            context.detach(token)

        self.assertEqual(
            envelope["trace_context"]["traceparent"],
            "00-1234567890abcdef1234567890abcdef-1234567890abcdef-01",
        )

    def test_http_client_headers_carry_active_trace_context(self):
        span_context = SpanContext(
            trace_id=0x1234567890ABCDEF1234567890ABCDEF,
            span_id=0x1234567890ABCDEF,
            is_remote=False,
            trace_flags=TraceFlags(TraceFlags.SAMPLED),
        )
        token = context.attach(
            trace.set_span_in_context(NonRecordingSpan(span_context))
        )
        try:
            headers = _headers()
        finally:
            context.detach(token)

        self.assertEqual(
            headers["traceparent"],
            "00-1234567890abcdef1234567890abcdef-1234567890abcdef-01",
        )


if __name__ == "__main__":
    unittest.main()

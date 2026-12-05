import logging
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection,fetch_bars
from assistant.deep_brain import predict

@api_view(["GET"])
def prediction(request):
    try:
        with connection() as conn:
            bars=fetch_bars(conn,"XAUUSD_l","M15",180)
        return Response(predict(bars))
    except Exception:
        logging.getLogger(__name__).exception("Experimental inference failed")
        return Response({"mode":"EXPERIMENTAL_ONLY","decision":"WAIT","reason":"INFERENCE_UNAVAILABLE"},status=503)

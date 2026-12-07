"""Run sentiment on a persistent server-side schedule, independent of browser tabs."""
import json
import logging
import os
import time
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError

def main():
    logging.basicConfig(level=logging.INFO)
    log=logging.getLogger("sentiment-worker")
    url=os.getenv("MARKET_API","http://market-api:8030")+"/sentiment"
    while True:
        try:
            with urlopen(url,timeout=10) as response:
                state=json.load(response)
            due=datetime.fromisoformat(state["next_analysis_at"])
            if state.get("auto_enabled") and state.get("configured") and datetime.now(timezone.utc)>=due:
                req=Request(url,data=b"{}",headers={"Content-Type":"application/json"},method="POST")
                with urlopen(req,timeout=55) as response:
                    result=json.load(response)
                log.info("Analysis completed: %s",result.get("created_at"))
        except HTTPError as exc:
            log.warning("Sentiment request HTTP %s",exc.code)
        except Exception as exc:
            log.warning("Sentiment check failed: %s",type(exc).__name__)
        time.sleep(10)

if __name__=="__main__":
    main()

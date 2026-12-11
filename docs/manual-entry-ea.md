# Manual entries from AI Signals

The checklist button submits one market order request per provider setup. The request includes the reviewed volume, structural stop and TP1. The API checks the current setup, news window, account, spread, quote and risk again when AmirCommandEA claims it. The EA checks the executable quote, account permissions and broker order parameters before sending. Orders use Fill or Kill. Market Execution can still fill at a different price.

## Enable on a demo account

1. Add the exact MT5 login, server and `DEMO` mode to the app's local `.env`. Set `AMIR_MANUAL_ENTRY_TOKEN` to a URL-safe random secret with at least 32 characters. Recreate `market-api` and `frontend`. Keep both ports on loopback. The frontend proxy supplies the token only for same-origin requests from the local AI Signals page.
2. Compile and attach the updated `mt5/AmirCommandEA.mq5` to `XAUUSD_l` in MetaEditor. Use the existing collector token and WebRequest URL. Enable `EnableManualEntries` and permit Algo Trading for this EA on the intended terminal.
3. For a confirmed setup in the entry zone, review Symbol, Volume, Stop Loss, TP1 and Side. Click **Open position via AmirCommandEA**, and confirm the order dialog. Use a risk percentage no greater than 0.5%.
4. Verify the deal and protective orders in MT5. A queued order expires quickly. If the page says the outcome is unknown or a claimed order needs reconciliation, inspect MT5 Trade and History before further entries. The system does not resend claimed commands.

In the expandable order form, **AI setup** requires the confirmed setup. **Manual entry** uses the direction, volume, stop, target and risk you enter and checks the reviewed live quote. Both require a separate approval and enforce the account, broker and risk limits. Manual entry supports up to 1.0% per order with AmirCommandEA 4.21 or later. AI setup orders remain capped at 0.5%.

The server stays disabled with blank environment settings. Real-account operation requires deliberate configuration of `REAL` and the exact real account. A demo broker fill and terminal verification should precede enabling a real account.

Manual quote review permits a configurable favorable price movement (`AMIR_MANUAL_FAVORABLE_DEVIATION`, default 1.0 symbol price units, valid range 0–5). The existing adverse tolerance and spread checks are retained. Both bounds remain subject to the stop/target and worst-entry risk checks at submission and EA claim; the EA receives the bounded range and rechecks it. A rejected or expired manual request can be reviewed again with the same order parameters under a new request ID. No automatic resubmission occurs. Unknown outcomes must still be reconciled in MT5.

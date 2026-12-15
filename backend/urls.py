from django.urls import path
from . import views
from .brain import prediction
from .sentiment import sentiment
urlpatterns = [path("bars",views.ingest),path("market",views.market),path("health",views.health),path("prediction",prediction),path("sentiment",sentiment)]

from .telemetry import telemetry,account
urlpatterns += [path("ea/telemetry",telemetry),path("account",account)]

from .gauge_performance import performance
urlpatterns += [path("gauge-performance", performance)]

from .gemini_skills import skills
urlpatterns += [path("gemini/skills",skills)]

from .gemini_skills import skill_history
urlpatterns += [path("gemini/skills/history",skill_history)]

from .decision import decision
urlpatterns += [path("decision",decision)]

from .probe import probe,probe_status
urlpatterns += [path("ea/probe",probe),path("ea/probe/status",probe_status)]

from . import data_health
urlpatterns += [
    path("data-health", data_health.summary),
    path("data-health/gaps", data_health.gaps),
    path("data-health/repairs", data_health.repairs),
    path("data-health/worker", data_health.worker),
]

from . import recovery
urlpatterns += [
    path("ea/recovery/next", recovery.next_range),
    path("ea/recovery/page", recovery.submit_page),
    path("data-health/recovery", recovery.health),
]

from .ingestion import live_ingestion
urlpatterns += [path("data-health/ingestion", live_ingestion)]

from .training_selection import prepare_training
urlpatterns += [path("data-health/training-selection", prepare_training)]

urlpatterns += [path("sentiment/groq", sentiment, {"provider":"groq"})]

urlpatterns += [path("groq/skills",skills,{"provider":"groq"}),path("groq/skills/history",skill_history,{"provider":"groq"})]

urlpatterns += [path("sentiment/openrouter", sentiment, {"provider":"openrouter"}),path("openrouter/skills",skills,{"provider":"openrouter"}),path("openrouter/skills/history",skill_history,{"provider":"openrouter"})]

urlpatterns += [path("sentiment/cloudflare", sentiment, {"provider":"cloudflare"}),path("cloudflare/skills",skills,{"provider":"cloudflare"}),path("cloudflare/skills/history",skill_history,{"provider":"cloudflare"})]

from . import manual_setup
urlpatterns += [
    path("manual-setup", manual_setup.current),
    path("manual-setup/history", manual_setup.history),
]

from .market_calendar import calendar as market_calendar
urlpatterns += [path("market-calendar", market_calendar)]

from . import entry_execution
urlpatterns += [
    path("manual-entry", entry_execution.entry_order),
    path("manual-entry/quote", entry_execution.manual_quote),
    path("manual-entry/<int:command_id>", entry_execution.entry_status),
    path("ea/manual-entry/claim", entry_execution.claim),
    path("ea/manual-entry/ack", entry_execution.acknowledge),
]

from .direct_forecasts import performance as direct_forecast_performance
urlpatterns += [path("direct-forecasts", direct_forecast_performance)]

from .kalman_outlook import performance as kalman_outlook_performance
urlpatterns += [path("kalman-outlook", kalman_outlook_performance)]

from .kalman_outlook import backtest as kalman_backtest
urlpatterns += [path("kalman-backtest", kalman_backtest)]

from .kalman_outlook import optimizer as kalman_optimizer
urlpatterns += [path("kalman-optimizer", kalman_optimizer)]

from .kalman_outlook import learning as kalman_learning
urlpatterns += [path("kalman-learning", kalman_learning)]

from .kalman_outlook import shadow_performance
urlpatterns += [path("kalman-shadow", shadow_performance)]

from .kalman_review import review as kalman_review
urlpatterns += [path("kalman-review", kalman_review)]

from .kalman_adaptive import research as kalman_adaptive
urlpatterns += [path("kalman-adaptive",kalman_adaptive)]

from . import kalman_regime
urlpatterns += [path("kalman-regime",kalman_regime.regime),path("kalman-regime/research",kalman_regime.research)]

urlpatterns += [path("kalman-regime/specialists",kalman_regime.specialists)]

from .kalman_directional import research as kalman_directional
urlpatterns += [path("kalman-directional",kalman_directional)]

from .kalman_directional import feature_research as kalman_feature_research
urlpatterns += [path("kalman-features",kalman_feature_research)]

from .kalman_directional import multiframe_research
urlpatterns += [path("kalman-multiframe",multiframe_research)]

from .kalman_directional import walkforward_research
urlpatterns += [path("kalman-walkforward",walkforward_research)]

from .kalman_directional import walkforward_v2
urlpatterns += [path("kalman-walkforward/v2",walkforward_v2)]

from .kalman_directional import directional_v2
urlpatterns += [path("kalman-directional/v2",directional_v2)]

from .kalman_directional import ensemble_research
urlpatterns += [path("kalman-ensemble",ensemble_research)]

from .kalman_directional import feature_selection
urlpatterns += [path("kalman-feature-selection",feature_selection)]

from .directional_shadow import performance as directional_shadow_performance
urlpatterns += [path("directional-shadow",directional_shadow_performance)]

from .kalman_bandit import research as kalman_bandit_research
urlpatterns += [path("kalman-bandit",kalman_bandit_research)]

from .kalman_bandit import sequential_research
urlpatterns += [path("kalman-qlearning",sequential_research)]

from .kalman_bandit import dqn_research
urlpatterns += [path("kalman-dqn",dqn_research)]

from .kalman_bandit import dqn_v4_research
urlpatterns += [path("kalman-dqn/v4",dqn_v4_research)]

from .kalman_bandit import dqn_v5_research
urlpatterns += [path("kalman-dqn/v5",dqn_v5_research)]

from .kalman_rl_forward import performance as kalman_rl_forward_performance
urlpatterns += [path("kalman-rl-forward",kalman_rl_forward_performance)]

from .kalman_bandit import residual_v6_research
urlpatterns += [path("kalman-dqn/v6",residual_v6_research)]

from .kalman_bandit import residual_v7_research
urlpatterns += [path("kalman-dqn/v7",residual_v7_research)]

from .kalman_bandit import residual_v8_research
urlpatterns += [path("kalman-dqn/v8",residual_v8_research)]

from .kalman_online_v9 import performance as kalman_online_v9_performance
urlpatterns += [path("kalman-online/v9",kalman_online_v9_performance)]

from .kalman_online_v10 import performance as kalman_online_v10_performance
urlpatterns += [path("kalman-online/v10",kalman_online_v10_performance)]

from .kalman_online_v11 import performance as kalman_online_v11_performance
urlpatterns += [path("kalman-online/v11",kalman_online_v11_performance)]

from .kalman_online_v12 import performance as kalman_online_v12_performance
urlpatterns += [path("kalman-online/v12",kalman_online_v12_performance)]

from .forward_performance import performance as forward_performance
urlpatterns += [path("forward-performance",forward_performance)]

from .strategy_history import history as strategy_history
urlpatterns += [path("strategy-history",strategy_history)]

from .strategy_forward import performance as strategy_forward
urlpatterns += [path("strategy-forward",strategy_forward)]

from .strategy_adaptive import performance as strategy_adaptive
urlpatterns += [path("strategy-adaptive",strategy_adaptive)]

from . import trading_journal
urlpatterns += [path("trading-journal",trading_journal.journal),path("trading-journal/<uuid:trade_id>/close",trading_journal.close)]

from .retraining import status as retraining_status
urlpatterns += [path("retraining",retraining_status)]

from .model_comparison import performance as model_comparison
urlpatterns += [path("model-comparison",model_comparison)]

from .market_drift import status as market_drift_status
urlpatterns += [path("market-drift",market_drift_status)]

from .live_chart import quote as live_chart_quote
urlpatterns += [path("live-chart/quote",live_chart_quote)]

from .live_chart import candles as live_chart_candles
urlpatterns += [path("live-chart/candles",live_chart_candles)]

from .chart_positions import positions as chart_positions
urlpatterns += [path("chart-positions",chart_positions)]

from .rolling_forecast import performance as rolling_forecast
urlpatterns += [path("rolling-forecast",rolling_forecast)]

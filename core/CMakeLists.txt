# Standard library only. Guarded by the core_dependency_guard CTest test.
add_library(equilibrium_core STATIC
    src/rng.cpp
    src/market.cpp
    src/fundamental_oracle.cpp
    src/noise_flow.cpp
    src/config.cpp
    src/order_book.cpp
    src/ledger.cpp
    src/agent.cpp
    src/agents/fixed_spread_maker.cpp
    src/agents/informed_trader.cpp
    src/agents/institutional_trader.cpp
    src/dealer/estimators.cpp
    src/dealer/quote_builder.cpp
    src/dealer/quote_policy.cpp
    src/agents/competitive_dealer.cpp
    src/engine.cpp
    src/run_summary.cpp
    src/learn/strategy_grid.cpp
    src/learn/regret_learner.cpp
    src/learn/payoff.cpp
    src/learn/run.cpp
    src/learn/learning_session.cpp
    src/learn/frozen.cpp
)
target_include_directories(equilibrium_core PUBLIC include)
target_link_libraries(equilibrium_core PRIVATE equilibrium_warnings)

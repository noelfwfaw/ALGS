"""Pages of resonance.

Every page is identified by a unique button, and `link()` records "click this
-> go there"; `UI.ui_goto()` then finds the shortest path from wherever the game
currently is.
"""

from module.base.button import Button
from module.resonance.assets import (
    ACTIVITY_ENTRY, ACTIVITY_LIMITED_TAB, BENTO_CHECK, CITY_CHECK, CREW_ROSTER_CHECK, DAILY_CHECK, DAILY_ENTRY,
    DAILY_HOME, DISPATCH_CHECK, EXCHANGE_HQ_TAB, EXCHANGE_HUB, FATIGUE_BENTO_ENTRY, FATIGUE_MODAL_CHECK,
    FATIGUE_REST_AREA_ENTRY, GARBAGE_CHECK, INVEST_CHECK, ISLAND_BEACH_CHECK, ISLAND_EXCHANGE_CHECK,
    ISLAND_EXCHANGE_ENTRY, ISLAND_FRIEND_CHECK, ISLAND_GARBAGE_OVERVIEW_CHECK, ISLAND_HUB_CHECK,
    ISLAND_HUB_ENTER, ISLAND_HUB_PROMO, ISLAND_INCOME_ENTRY,
    ISLAND_INVEST_TAB_CHECK, ISLAND_PROMO_CHECK, ISLAND_REVENUE_CHECK,
    LOCAL_SHOP_CHECK, LOCAL_SHOP_REST_ENTRY, MAIL_CHECK, MAIN_CHECK, MAIN_CREW_ENTRY, MAIN_START_ENGINE,
    MAIN_TERMINAL, MAIN_TRAIN_PREP, MAIN_VISIT_CITY, MAP_EXCHANGE, MAP_FATIGUE_PLUS, MAP_ZOOM_PLUS, OP_BACK,
    OP_DETAIL, OP_HUB, OP_TAB, OP_TEAM, PASS_ENTRY, PASS_REWARDS_SELECTED, PASS_TASKS_SELECTED, PREP_CHECK,
    PREP_SURVEY_ENTRY, PREP_TAB, REST_AREA_DRINK_BUY, REST_AREA_DRINK_ENTRY, SHOP_ENTRY, SHOP_HQ, SHOP_HQ_TAB,
    SURVEY_SETTING, TERMINAL_CHECK, TERMINAL_DISPATCH_ENTRY, TRADE_BUY_CHECK, TRADE_BUY_TAB, TRADE_HUB_BUY,
    TRADE_HUB_CHECK, TRADE_HUB_INVEST, TRADE_HUB_SELL, TRADE_HUB_WAREHOUSE, TRADE_SELL_CHECK, TRADE_SELL_TAB,
    TRADE_WAREHOUSE_CHECK, TRAIN_GARBAGE_ENTRY,
    TRAIN_FORMATION_CHECK, TRAIN_FORMATION_TAB, TRAIN_MAINT_CHECK,
)
from module.ui.page import Page
from module.resonance import assets


# Page's registry is shared across games.
page_resonance_city = Page(CITY_CHECK)
page_resonance_main = Page((MAIN_CHECK, MAIN_TERMINAL, MAIN_TRAIN_PREP))
page_main = page_resonance_main
page_daily = Page(DAILY_CHECK)
page_resonance_revenue_report = Page(assets.DAILY_LIKE_REPORT)
page_resonance_ranking = Page(assets.DAILY_LIKE_RANKING)
page_resonance_terminal = Page(TERMINAL_CHECK)
page_resonance_dispatch = Page(DISPATCH_CHECK)
page_resonance_prep = Page(PREP_CHECK)
page_resonance_survey = Page(SURVEY_SETTING)
page_resonance_operations = Page(OP_HUB)
page_resonance_operation_detail = Page(OP_DETAIL)
page_resonance_operation_team = Page(OP_TEAM)
page_resonance_pass = Page((PASS_REWARDS_SELECTED, PASS_TASKS_SELECTED))
page_resonance_shop = Page((SHOP_HQ, SHOP_HQ_TAB))
page_resonance_exchange = Page(EXCHANGE_HUB)
page_resonance_crew = Page(CREW_ROSTER_CHECK)
page_resonance_mail = Page(MAIL_CHECK)
page_resonance_profile_drawer = Page(assets.PROFILE_DRAWER_CHECK)
PROFILE_OUTSIDE_BTN = Button(  # alas-lint: allow - click outside the drawer after matching its template
    area=(940, 340, 1000, 400), color=(0, 0, 0), button=(940, 340, 1000, 400), name='PROFILE_OUTSIDE',
)
page_resonance_activity = Page(ACTIVITY_LIMITED_TAB)
page_resonance_world_map = Page(MAP_ZOOM_PLUS)
page_resonance_map_station = Page(MAP_EXCHANGE)
page_resonance_fatigue = Page(FATIGUE_MODAL_CHECK)
page_resonance_bento = Page(BENTO_CHECK)
page_resonance_rest_area = Page(REST_AREA_DRINK_ENTRY)
page_resonance_rest_drink = Page(REST_AREA_DRINK_BUY)
page_resonance_local_shop = Page(LOCAL_SHOP_CHECK)
page_resonance_aquarium_hub = Page(assets.AQUARIUM_HUB)
page_resonance_aquarium_shop = Page(assets.AQUARIUM_SHOP)
page_resonance_trade_hub = Page(TRADE_HUB_CHECK)
page_resonance_trade_invest = Page(INVEST_CHECK)
page_resonance_trade_buy = Page(TRADE_BUY_CHECK)
page_resonance_trade_sell = Page(TRADE_SELL_CHECK)
page_resonance_trade_warehouse = Page(TRADE_WAREHOUSE_CHECK)
page_resonance_train_maint = Page(TRAIN_MAINT_CHECK)
page_resonance_train_formation = Page(TRAIN_FORMATION_CHECK)
page_resonance_passenger_manage = Page(assets.PASSENGER_MANAGE)
page_resonance_passenger_hub = Page(assets.PASSENGER_HUB)
page_resonance_passenger_destination = Page((
    assets.PASSENGER_AD_DEST, assets.PASSENGER_LEAFLET_DEST,
))
page_resonance_passenger_offer = Page((
    assets.PASSENGER_AD_CHANNEL, assets.PASSENGER_AD_MAGAZINE, assets.PASSENGER_LEAFLET_PLACE,
))
page_resonance_passenger_leaflet_quantity = Page(assets.PASSENGER_LEAFLET_CANCEL)
page_resonance_passenger_print_quantity = Page(assets.PASSENGER_PRINT_CANCEL)
page_resonance_garbage = Page(GARBAGE_CHECK)
page_resonance_island_hub = Page(ISLAND_HUB_CHECK)
page_resonance_island_promo = Page(ISLAND_PROMO_CHECK)
page_resonance_island_exchange = Page(ISLAND_EXCHANGE_CHECK)
page_resonance_island_beach = Page(ISLAND_BEACH_CHECK)
page_resonance_island_revenue = Page((ISLAND_REVENUE_CHECK, ISLAND_INVEST_TAB_CHECK))
page_resonance_island_friend = Page(ISLAND_FRIEND_CHECK)
page_resonance_island_garbage = Page(ISLAND_GARBAGE_OVERVIEW_CHECK)
page_resonance_prison_hub = Page(assets.PRISON_HUB)
page_resonance_prison = Page(assets.PRISON_CENTER)
page_resonance_prison_orders = Page(assets.PRISON_ORDER)
page_resonance_prison_daily = Page(assets.PRISON_DAILY)
page_resonance_prison_weekly = Page(assets.PRISON_WEEKLY)
page_resonance_prison_weekly_amount = Page(assets.PRISON_WEEKLY_AMOUNT)
page_resonance_prison_procure = Page(assets.PRISON_PROCURE)
page_resonance_prison_warehouse = Page(assets.PRISON_WAREHOUSE)
page_resonance_prison_roster = Page(assets.PRISON_ROSTER)
page_resonance_prison_admission_filter = Page(assets.PRISON_ADMISSION_FILTER_CANCEL)
page_resonance_prison_admission = Page(assets.PRISON_ADMISSION)
page_resonance_prison_workshop = Page((assets.PRISON_WORKSHOP, assets.PRISON_WORKSHOP_ACTIVE))
page_resonance_prison_production = Page(assets.PRISON_PRODUCTION)
page_resonance_prison_raw = Page(assets.PRISON_RAW)
page_resonance_prison_editor = Page(assets.PRISON_EDITOR)
page_resonance_prison_team = Page((assets.PRISON_TEAM_SELECT, assets.PRISON_TEAM_CONFIRM))
page_resonance_prison_transfer = Page(assets.PRISON_TRANSFER)
page_resonance_prison_release_list = Page(assets.PRISON_RELEASE_LIST)
page_resonance_dive_promo = Page(assets.DIVE_ENTER)
page_resonance_dive_hub = Page(assets.DIVE_HUB)
page_resonance_dive_points = Page(assets.DIVE_POINTS_OVERLAY)
page_resonance_dive_depth = Page(assets.DIVE_DEPTH)
page_resonance_dive_strategy = Page((assets.DIVE_STRATEGY, assets.DIVE_STRATEGY_CONFIRM))
page_resonance_dive_formation = Page(assets.DIVE_FORMATION)
page_resonance_dive_map = Page(assets.DIVE_PLANE)
page_resonance_dive_interval = Page(assets.DIVE_INTERVAL)

page_main.link(DAILY_ENTRY, page_daily)
page_main.link(assets.DAILY_LIKE_TODAY, page_resonance_revenue_report)
page_resonance_revenue_report.link(assets.DAILY_LIKE_RANKING_ENTRY, page_resonance_ranking)
page_resonance_revenue_report.link(DAILY_HOME, page_main)
page_resonance_ranking.link(DAILY_HOME, page_main)
page_resonance_dive_promo.link(assets.DIVE_ENTER, page_resonance_dive_hub)
page_resonance_dive_promo.link(DAILY_HOME, page_main)
page_resonance_dive_hub.link(assets.DIVE_START, page_resonance_dive_depth)
page_resonance_dive_hub.link(assets.DIVE_BACK, page_resonance_dive_promo)
page_resonance_dive_hub.link(assets.DIVE_REWARDS, page_resonance_dive_points)
page_resonance_dive_points.link(assets.DIVE_DISMISS, page_resonance_dive_hub)
page_resonance_dive_depth.link(assets.DIVE_BACK, page_resonance_dive_hub)
page_resonance_dive_strategy.link(assets.DIVE_BACK, page_resonance_dive_depth)
page_resonance_dive_formation.link(assets.DIVE_BACK, page_resonance_dive_strategy)
page_resonance_prison_hub.link(assets.PRISON_ENTER, page_resonance_prison)
page_resonance_prison.link(assets.PRISON_ORDER_ENTRY, page_resonance_prison_orders)
page_resonance_prison.link(assets.PRISON_WAREHOUSE_ENTRY, page_resonance_prison_warehouse)
page_resonance_prison.link(assets.PRISON_PRISONERS, page_resonance_prison_roster)
page_resonance_prison_roster.link(assets.PRISON_ADMISSION_ENTRY, page_resonance_prison_admission)
page_resonance_prison_admission_filter.link(assets.PRISON_ADMISSION_FILTER_CANCEL, page_resonance_prison_admission)
page_resonance_prison_orders.link(assets.PRISON_DAILY_ENTRY, page_resonance_prison_daily)
page_resonance_prison_orders.link(assets.PRISON_WEEKLY_ENTRY, page_resonance_prison_weekly)
page_resonance_prison.link(assets.PRISON_PROCURE_ENTRY, page_resonance_prison_procure)
page_resonance_prison_weekly_amount.link(assets.PRISON_WEEKLY_CANCEL, page_resonance_prison_weekly)
page_resonance_prison_workshop.link(assets.PRISON_PRODUCTION_ENTRY, page_resonance_prison_production)
page_resonance_prison_workshop.link(assets.PRISON_WORKSHOP_EDIT, page_resonance_prison_editor)
page_resonance_prison_transfer.link(assets.PRISON_RELEASE_ENTRY, page_resonance_prison_release_list)
page_resonance_prison_release_list.link(assets.PRISON_RELEASE_LIST, page_resonance_prison_transfer)
for prison_page, previous in (
    (page_resonance_prison, page_resonance_prison_hub),
    (page_resonance_prison_orders, page_resonance_prison),
    (page_resonance_prison_daily, page_resonance_prison_orders),
    (page_resonance_prison_weekly, page_resonance_prison_orders),
    (page_resonance_prison_procure, page_resonance_prison),
    (page_resonance_prison_warehouse, page_resonance_prison),
    (page_resonance_prison_roster, page_resonance_prison),
    (page_resonance_prison_admission, page_resonance_prison_roster),
    (page_resonance_prison_workshop, page_resonance_prison),
    (page_resonance_prison_production, page_resonance_prison_workshop),
    (page_resonance_prison_raw, page_resonance_prison),
    (page_resonance_prison_editor, page_resonance_prison_workshop),
    (page_resonance_prison_team, page_resonance_prison_editor),
    (page_resonance_prison_transfer, page_resonance_prison),
):
    prison_page.link(OP_BACK, previous)
    prison_page.link(DAILY_HOME, page_main)
page_resonance_prison_hub.link(OP_BACK, page_resonance_terminal)
page_resonance_prison_hub.link(DAILY_HOME, page_main)
page_main.link(MAIN_TERMINAL, page_resonance_terminal)
page_main.link(MAIN_VISIT_CITY, page_resonance_city)
page_main.link(MAIN_START_ENGINE, page_resonance_world_map)
page_main.link(MAIN_CREW_ENTRY, page_resonance_crew)
page_main.link(ACTIVITY_ENTRY, page_resonance_activity)
page_resonance_activity.link(DAILY_HOME, page_main)
page_resonance_activity.link(OP_BACK, page_main)
page_resonance_terminal.link(DAILY_HOME, page_main)
page_resonance_terminal.link(TERMINAL_DISPATCH_ENTRY, page_resonance_dispatch)
page_resonance_terminal.link(PREP_TAB, page_resonance_prep)
page_resonance_dispatch.link(DAILY_HOME, page_main)
page_resonance_dispatch.link(OP_BACK, page_resonance_terminal)
page_resonance_prep.link(DAILY_HOME, page_main)
page_resonance_prep.link(PREP_SURVEY_ENTRY, page_resonance_survey)
page_resonance_survey.link(OP_BACK, page_resonance_prep)
page_resonance_survey.link(DAILY_HOME, page_main)
page_resonance_crew.link(DAILY_HOME, page_main)
page_resonance_crew.link(OP_BACK, page_main)
page_resonance_mail.link(DAILY_HOME, page_main)
page_resonance_profile_drawer.link(PROFILE_OUTSIDE_BTN, page_main)
page_resonance_city.link(DAILY_HOME, page_main)
page_resonance_city.link(assets.AQUARIUM_CITY_ENTRY, page_resonance_aquarium_hub)
page_resonance_aquarium_hub.link(assets.AQUARIUM_BUY_ENTRY, page_resonance_aquarium_shop)
page_resonance_aquarium_hub.link(OP_BACK, page_resonance_city)
page_resonance_aquarium_hub.link(DAILY_HOME, page_main)
page_resonance_aquarium_shop.link(OP_BACK, page_resonance_aquarium_hub)
page_resonance_aquarium_shop.link(DAILY_HOME, page_main)
page_resonance_world_map.link(DAILY_HOME, page_main)
page_resonance_world_map.link(OP_BACK, page_main)
page_resonance_world_map.link(MAP_FATIGUE_PLUS, page_resonance_fatigue)
page_resonance_fatigue.link(DAILY_HOME, page_main)
page_resonance_fatigue.link(FATIGUE_BENTO_ENTRY, page_resonance_bento)
page_resonance_fatigue.link(FATIGUE_REST_AREA_ENTRY, page_resonance_rest_area)
page_resonance_bento.link(OP_BACK, page_resonance_fatigue)
page_resonance_bento.link(DAILY_HOME, page_main)
page_resonance_rest_area.link(REST_AREA_DRINK_ENTRY, page_resonance_rest_drink)
page_resonance_rest_area.link(LOCAL_SHOP_REST_ENTRY, page_resonance_local_shop)
page_resonance_rest_area.link(DAILY_HOME, page_main)
page_resonance_rest_drink.link(OP_BACK, page_resonance_rest_area)
page_resonance_rest_drink.link(DAILY_HOME, page_main)
page_resonance_local_shop.link(DAILY_HOME, page_main)
page_resonance_map_station.link(DAILY_HOME, page_main)
page_resonance_map_station.link(OP_BACK, page_resonance_world_map)
page_resonance_map_station.link(MAP_EXCHANGE, page_resonance_trade_hub)
page_daily.link(DAILY_HOME, page_main)
page_daily.link(OP_TAB, page_resonance_operations)
page_resonance_operations.link(DAILY_HOME, page_main)
page_resonance_operation_detail.link(OP_BACK, page_resonance_operations)
page_resonance_operation_team.link(OP_BACK, page_resonance_operation_detail)
page_main.link(PASS_ENTRY, page_resonance_pass)
page_resonance_pass.link(DAILY_HOME, page_main)
page_main.link(SHOP_ENTRY, page_resonance_shop)
page_resonance_shop.link(OP_BACK, page_main)
page_resonance_exchange.link(EXCHANGE_HQ_TAB, page_resonance_shop)
page_resonance_exchange.link(DAILY_HOME, page_main)
page_resonance_trade_hub.link(DAILY_HOME, page_main)
page_resonance_trade_hub.link(OP_BACK, page_resonance_city)
page_resonance_trade_hub.link(TRADE_HUB_BUY, page_resonance_trade_buy)
page_resonance_trade_hub.link(TRADE_HUB_SELL, page_resonance_trade_sell)
page_resonance_trade_hub.link(TRADE_HUB_INVEST, page_resonance_trade_invest)
page_resonance_trade_hub.link(TRADE_HUB_WAREHOUSE, page_resonance_trade_warehouse)
page_resonance_trade_warehouse.link(OP_BACK, page_resonance_trade_hub)
page_resonance_trade_warehouse.link(DAILY_HOME, page_main)
page_resonance_trade_invest.link(OP_BACK, page_resonance_trade_hub)
page_resonance_trade_invest.link(DAILY_HOME, page_main)
page_resonance_trade_buy.link(TRADE_SELL_TAB, page_resonance_trade_sell)
page_resonance_trade_buy.link(OP_BACK, page_resonance_trade_hub)
page_resonance_trade_buy.link(DAILY_HOME, page_main)
page_resonance_trade_sell.link(TRADE_BUY_TAB, page_resonance_trade_buy)
page_resonance_trade_sell.link(OP_BACK, page_resonance_trade_hub)
page_resonance_trade_sell.link(DAILY_HOME, page_main)
page_main.link(MAIN_TRAIN_PREP, page_resonance_train_maint)
page_resonance_train_maint.link(TRAIN_FORMATION_TAB, page_resonance_train_formation)
page_resonance_train_formation.link(DAILY_HOME, page_main)
page_main.link(assets.PASSENGER_ENTRY, page_resonance_passenger_manage)
page_resonance_passenger_manage.link(assets.PASSENGER_MANAGE, page_main)
page_resonance_passenger_manage.link(assets.PASSENGER_RECRUIT, page_resonance_passenger_hub)
page_resonance_passenger_hub.link(OP_BACK, page_resonance_passenger_manage)
page_resonance_passenger_destination.link(DAILY_HOME, page_main)
page_resonance_passenger_offer.link(DAILY_HOME, page_main)
page_resonance_passenger_leaflet_quantity.link(assets.PASSENGER_LEAFLET_CANCEL, page_resonance_passenger_offer)
page_resonance_passenger_print_quantity.link(assets.PASSENGER_PRINT_CANCEL, page_resonance_passenger_destination)
page_resonance_train_maint.link(TRAIN_GARBAGE_ENTRY, page_resonance_garbage)
page_resonance_train_maint.link(DAILY_HOME, page_main)
page_resonance_train_maint.link(OP_BACK, page_main)
page_resonance_garbage.link(DAILY_HOME, page_main)
page_resonance_garbage.link(OP_BACK, page_resonance_train_maint)
page_resonance_island_hub.link(DAILY_HOME, page_main)
page_resonance_island_hub.link(ISLAND_HUB_PROMO, page_resonance_island_promo)
page_resonance_island_hub.link(ISLAND_EXCHANGE_ENTRY, page_resonance_island_exchange)
page_resonance_island_hub.link(ISLAND_HUB_ENTER, page_resonance_island_beach)
page_resonance_island_promo.link(OP_BACK, page_resonance_island_hub)
page_resonance_island_promo.link(DAILY_HOME, page_main)
page_resonance_island_exchange.link(OP_BACK, page_resonance_island_hub)
page_resonance_island_exchange.link(DAILY_HOME, page_main)
page_resonance_island_beach.link(OP_BACK, page_resonance_island_hub)
page_resonance_island_beach.link(DAILY_HOME, page_main)
page_resonance_island_beach.link(ISLAND_INCOME_ENTRY, page_resonance_island_revenue)
page_resonance_island_revenue.link(OP_BACK, page_resonance_island_beach)
page_resonance_island_revenue.link(DAILY_HOME, page_main)
page_resonance_island_friend.link(OP_BACK, page_resonance_island_beach)
page_resonance_island_garbage.link(OP_BACK, page_resonance_island_beach)

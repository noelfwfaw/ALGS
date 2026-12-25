"""肉鸽配置页的分组、选项位置和表单监听字段。"""

ROGUE_SECTIONS = {
    "Route": (
        "RogueWorld",
        "RogueSeasonDifficulty",
        "RogueSeasonSavePt",
        "RogueDreamMode",
        "RogueDistortionAdapt",
        "RogueRoute",
        "RogueAvoidElite",
        "RogueHerald",
    ),
    "Cooking": (
        "RogueCookingDish1",
        "RogueCookingDish2",
        "RogueCookingPriority",
        "RogueCookingSlot1",
        "RogueCookingSlot2",
        "RogueCookingSlot3",
    ),
    "Build": (
        "RogueMember",
        "RogueSlot1Member",
        "RogueSlot2Member",
        "RogueSlot3Member",
        "RogueSparkFilter",
        "RogueGodSparkFilter",
        "RogueGodSparkFirst",
        "RogueSparkCheck",
        "RogueSparkCheckCard",
        "RogueRemoveMember",
        "RogueDelete",
        "RogueDeleteFilter",
        "RogueMeditate",
        "RogueCopyMember",
        "RogueCopyCard",
        "RogueSeasonMemoryCard",
        "RogueSeasonMemoryMember",
        "RogueSeasonMemoryFallbackMember",
        "RogueEquipFilter",
        "RoguePick",
    ),
    "Fate": ("RogueFateMainFilter", "RogueFateCoreFilter", "RogueFateCapture"),
    "Events": ("RogueEventPick", "RogueEventCapture"),
    "Settlement": ("RogueSaveKeep", "RogueRuns", "RogueLoop", "RogueStopBeacon", "RogueCure"),
}
ROGUE_SLOT_MEMBER_ARGS = ("RogueSlot1Member", "RogueSlot2Member", "RogueSlot3Member")
ROGUE_BUILD_PICKERS = {
    "RogueSparkFilter": "rogue_spark_picker",
    "RogueGodSparkFilter": "rogue_spark_picker",
    "RogueSparkCheckCard": "rogue_spark_check_picker",
    "RogueDeleteFilter": "rogue_remove_picker",
}
ROGUE_HIDDEN_BUILD_ARGS = (*ROGUE_BUILD_PICKERS, "RogueDelete")
ROGUE_PICKER_WATCH_ARGS = ROGUE_SLOT_MEMBER_ARGS + ("RogueRemoveMember",)
ROGUE_SPARK_WATCH_PATHS = {
    f"ChaoszeroRogue.ChaoszeroRogue.{arg}" for arg in ROGUE_PICKER_WATCH_ARGS
}
ROGUE_CIRCLED_INDEX = ("①", "②", "③", "④", "⑤", "⑥")
ROGUE_SPARK_CUSTOM_OPTION = "__custom__"
ROGUE_CARD_POSITIONS = {1: "Left", 2: "Middle", 3: "Right"}
ROGUE_PARTY_SLOTS = {1: "Slot1", 2: "Slot2", 3: "Slot3"}
ROGUE_POSITION_LABELS = {
    "RoguePick": ROGUE_CARD_POSITIONS,
    "RogueHerald": ROGUE_CARD_POSITIONS,
    "RogueMember": ROGUE_PARTY_SLOTS,
    "RogueRemoveMember": ROGUE_PARTY_SLOTS,
    "RogueCopyMember": {0: "FollowSparkMember", **ROGUE_PARTY_SLOTS},
    "RogueSeasonMemoryMember": ROGUE_PARTY_SLOTS,
    "RogueSeasonMemoryFallbackMember": ROGUE_PARTY_SLOTS,
    "RogueSaveKeep": {0: "DecomposeAll", **ROGUE_PARTY_SLOTS},
}

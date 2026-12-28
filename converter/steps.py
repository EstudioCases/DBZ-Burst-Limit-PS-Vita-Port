"""Arena 228 conversion graph. Commands receive only validated local paths."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Task:
    name: str
    group: str
    requires: tuple[str, ...]
    weight: float
    args: tuple[str, ...]


def recipe(source: Path, workers=2):
    long = source / "LONG2DATA"
    subs = {"%": long / "LONG2DATA_EU.CPK", "$": long, "afs": long / "SFD/MOVIE.AFS",
            "bgm": long / "SOUND/ADX/BGM.AFS", "sfd": long / "SFD", "@": workers}
    jobs = {}

    def add(key, cost=2, args="%", after="", tool=None):
        words = tuple(str(subs.get(x, x)) for x in args.split())
        command = tool or key
        path = command if "/" in command else "tools/" + command
        if key in jobs:
            raise ValueError(key)
        jobs[key] = Task(key, group, tuple(after.split()), cost, (path + ".py", *words))
        return key

    def chain(names, costs, after=""):
        for name, cost in zip(names.split(), costs, strict=True):
            after = add(name, cost, after=after)
        return after

    group = "models"
    add("pack_fighters", 52, "% --out build/blm")
    roster = ("BCGOK BCVGT BCPIC BCTRX BC18G BCKLL BC16G BC17G BCBDK BCBRL BCCEL "
              "BCFRZ BCGHM BCGHS BCGNY BCNAP BCRAD BCRCM BCSBM BCTSH BCYMC")
    actors = []
    for i, code in enumerate(roster.split()):
        src = f"build/blm/fighter{i}.blm"
        ref = f"build/bvg1/fighter{i}.bvg"
        target = f"build/bvg2/fighter{i}.bvg"
        tmp = add("batch" + str(i), 1, f"{src} {ref}", "pack_fighters", "batch")
        actors.append(add("actor" + str(i), 2, f"% {code} {src} {ref} {target}", tmp, "ubc_actor"))
    add("posebank", 13, "build/bvg2 build/data", " ".join(actors))
    add("forms", 36, "% --workers @", "posebank")
    add("wardrobe", 60, "% --wardrobe --workers @", "forms", "forms")
    add("share_poses", 2, "", "wardrobe")
    add("combo_motion", 55, "% --workers @", "share_poses")
    chain("toon faces materials face_mips", [23, 26, 22, 38], "share_poses")
    add("flow_mesh", 24, "% --generate", "face_mips combo_motion")
    add("nap", 2, after="flow_mesh")
    add("compact_banks", 248, "--data build/data --models tests/models.tsv --base build/blm "
        "--forms build/blm --archive % --out build/bvg5 --report tests/banks.tsv", "combo_motion")
    add("actor_mips", 28, after="compact_banks nap")
    add("alt", 26, after="actor_mips")
    add("gaze", 40, after="pack_poses alt half_cam")

    group = "motion"
    add("motion_joints", 20, after="combo_motion")
    add("body_joints", 4, after="motion_joints")
    add("impact_motion", 50, "% --workers @", "combo_motion")
    chain("impact_air battle_lens", [42, 48], "impact_motion")
    add("pack_throws", 46, after="combo_motion")
    add("round_motion", 22, "% --audit", "pack_throws")
    add("finish_motion", 23, "% --audit", "round_motion")
    add("pack_direction", 4, after="finish_motion")
    # Keep the new UAM1 passes in sequence. Both read the unchanged
    # working BVG models and the same base motion bank.
    add("links227", 39, "%", "combo_motion")
    add("rush227", 52, "%", "links227")
    add("roles227", 9, "%", "pack_throws")
    add("poses227", 136, "%", "pack_basic")
    add("pack_basic", 201, "--archive % --out build/basic", "combo_motion")
    add("compact_basic", 72, "build/basic", "pack_basic")
    add("pack_space", 65, "build/basic build/matrices", "compact_basic body_joints")
    add("pack_poses", 82, "--archive %", "pack_space")
    add("pack_ki206", 46, "% --workers @", "combo_motion")
    add("crush", 38, "% --crush219 --workers @", "pack_ki206", "pack_ki206")
    chain("ki_throw pack_taunt207 ult_motion216 pack_pursuit tutorial_pose",
          [22, 43, 26, 65, 12], "crush pack_throws")
    chain("sky_pose214 sky_motion212", [20, 64], "combo_motion")
    add("contest_motion213", 91, after="sky_motion212 faces")

    group = "menus"
    add("pack_ui", 1, "% build/data/logos.blu --scene logos")
    chain("title front", [2, 20], "pack_ui")
    add("atlas", 1, "", "front")
    add("portraits", 4, after="atlas")
    add("form_portraits", 2, "% --sheet build/form_faces.png", "portraits")
    add("venues", 73, "% --sheet build/venues.png", "form_portraits")
    chain("world pack_select pack_loadout panels battle pack_spark_hud zmap room",
          [40, 18, 1, 7, 2, 2, 5, 1], "venues")
    chain("pack_fx pack_floor sky_particles212", [6, 8, 10], "room")
    add("front_motion", 9, "% build/data/main_motion.pal", "front")
    add("zchron", 19, "% build/data/zchron.bin --layers vita/z_layers.h", "front_motion")
    add("tutorial_draw", 14, after="zchron")
    add("front_channels", 28, "% build/data/front196.pal", "tutorial_draw")
    add("trial_ui", 3, "% vita/trial_ui.h build/data/trial197.pal", "front_channels")
    add("trial_motion", 34, "afs --dll tools/trial_pack.dll", "trial_ui")
    chain("select198 stage198", [9, 25], "trial_motion")
    add("stage_motion", 46, "afs --dll tools/stage_encoder.dll", "stage198")
    chain("picker199 vs_load pack_cutin sky212 cloud212", [1, 1, 4, 14, 51], "stage_motion")
    add("pack_versus", 190, after="dialogue")

    group = "story"
    add("dialogue", 46, "--archive % --cache build/spx")
    add("drama_text", 1, after="dialogue")
    chain("drama_direct drama_shared world_camera scene_light half_cam",
          [40, 55, 58, 28, 45], "drama_text share_poses")
    add("pack_spx", 36, "% --out build/data/spx.nau", "dialogue")
    chain("pack_piece_movie piece208 live_cards219", [81, 69, 53], "faces drama_shared")
    add("pack_tutorial_movie", 15, after="dialogue faces")

    group = "audio"
    add("pack_menu_audio", 1, "$ build/data/menu.nau")
    add("voice_en", 1, "$ build/data/combat.nau --voices US", "pack_menu_audio", "pack_nat_audio")
    add("voice_ja", 1, "$ build/data/combat_jp.nau --voices JP", "voice_en", "pack_nat_audio")
    add("pack_battle", 24, "% --report tests/clips.tsv", "voice_ja")
    chain("pack_announce pack_interface pack_ground pack_ambience pack_body_audio pack_rocket "
          "pack_selvoice pack_fatigue_voice sky_audio212", [1, 1, 24, 1, 1, 2, 1, 2, 3], "pack_battle")
    add("contest_audio213", 26, "% $", "sky_audio212")
    chain("pack_tutorial_voice pack_tutorial_dub", [7, 2], "contest_audio213")
    add("pack_carddub219", 92, "% --dll tools --streams $", "voice_ja")
    add("pack_select_bgm", 4, "--afs bgm", "voice_ja")
    add("drama_audio", 79, "--root $", "voice_ja")
    add("pack_dialogue", 9, "tools/wav", "drama_audio")
    chain("pack_scene_pan pack_piece_dub", [34, 65], "pack_dialogue dialogue")
    add("pack_scene_bgm", 12, "--root $", "pack_select_bgm")
    chain("pack_transform_audio battle_lips", [4, 7], "pack_tutorial_dub")
    add("pack_basic_audio", 33, "% --root .", "battle_lips")
    chain("pack_throw_audio pack_form_audio pack_ki_audio206", [25, 34, 26], "pack_basic_audio")

    group = "movies"
    add("movies", 245, "sfd build/data --only OPENING ENDING ENDING2 ENDING3", tool="movie/convert")
    return jobs

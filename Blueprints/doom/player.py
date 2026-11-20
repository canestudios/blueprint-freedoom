from doom import campaign, console
from doom.common import KEYS, SCALE, TIC, mode_now, show_sprite, xy
from doom.state import DoomPlayerState
from doom.visual import sprite_view, view_rotation

# Python's pairs of (key, weapon) and (key, direction): a map keeps the order they are written in.
WEAPON_KEYS: dict[str, str] = {
    "One": "fist",
    "Two": "pistol",
    "Three": "shotgun",
    "Four": "chaingun",
    "Five": "rocket",
    "Six": "plasma",
    "Seven": "bfg",
    "Eight": "chainsaw",
}
SCROLL_KEYS: dict[str, int] = {"MouseScrollUp": 1, "MouseScrollDown": -1}
WEAPON_CYCLE: list[str] = ["fist", "chainsaw", "pistol", "shotgun", "chaingun", "rocket", "plasma", "bfg"]
WALK_SPEED = 500.0
RUN_SPEED = 900.0


class DoomMarine(Character):
    camera = component(CameraComponent, parent="CapsuleComponent")
    # What the other players see of this marine: a camera-facing sprite (hidden on its own screen).
    sprite = component(MaterialBillboardComponent, parent="CapsuleComponent")
    frame: str
    view_stem: str
    view_rotation: int
    flipped: bool
    clock: float
    death_clock: float
    sprite_shown: bool
    noclip_applied: bool

    def post_init(self) -> None:
        self.frame = ""
        self.view_stem = ""
        self.view_rotation = 0
        self.flipped = False
        self.clock = 0.0
        self.death_clock = 0.0
        self.sprite_shown = True
        self.noclip_applied = False

    def doom_state(self) -> DoomPlayerState:
        """This marine's DoomPlayerState (None until the engine has assigned it)."""
        return cast(DoomPlayerState, self.PlayerState)

    def start_index(self) -> int:
        """Which Doom player start (0-3) this marine belongs to."""
        ps = self.doom_state()
        return ps.start_index if ps is not None else 0

    def begin_play(self) -> None:
        # CMC floats ~2.15 UE units above its floor. Leave that space inside a Doom
        # 56-unit opening; otherwise exact-height doorways trap the full-height capsule.
        CapsuleComponent.SetCapsuleSize(self.CapsuleComponent, 32.0, 54.8, True)
        PrimitiveComponent.SetCollisionResponseToChannel(
            self.CapsuleComponent, ECollisionChannel.ECC_Visibility, ECollisionResponse.ECR_Block
        )
        movement = as_(CharacterMovementComponent, self.CharacterMovement)
        movement.MaxStepHeight = 24 * SCALE
        movement.MaxWalkSpeed = WALK_SPEED
        CharacterMovementComponent.SetWalkableFloorAngle(movement, 60.0)
        self.bUseControllerRotationYaw = True
        SceneComponent.K2_SetRelativeLocation(self.camera, KismetMathLibrary.MakeVector(0.0, 0.0, 25.05), False, True)
        CameraComponent.SetFieldOfView(self.camera, 90.0)
        self.camera.bUsePawnControlRotation = True
        CameraComponent.SetPostProcessBlendWeight(self.camera, 1.0)
        SceneComponent.SetMobility(self.sprite, EComponentMobility.Movable)
        PrimitiveComponent.SetCollisionEnabled(self.sprite, ECollisionEnabled.NoCollision)

    def apply_noclip(self) -> None:
        """IDCLIP on this machine's copy of the marine: walls and things stop blocking it and it flies level.

        The monsters still see it (the capsule keeps answering the visibility traces).
        """
        ps = self.doom_state()
        want = ps.noclip if ps is not None else False
        if want == self.noclip_applied:
            return
        self.noclip_applied = want
        reply = ECollisionResponse.ECR_Ignore if want else ECollisionResponse.ECR_Block
        PrimitiveComponent.SetCollisionResponseToChannel(self.CapsuleComponent, ECollisionChannel.ECC_WorldStatic, reply)
        PrimitiveComponent.SetCollisionResponseToChannel(self.CapsuleComponent, ECollisionChannel.ECC_WorldDynamic, reply)
        movement = as_(CharacterMovementComponent, self.CharacterMovement)
        movement.BrakingDecelerationFlying = 4096.0
        movement.MaxFlySpeed = movement.MaxWalkSpeed
        CharacterMovementComponent.SetMovementMode(
            movement, EMovementMode.MOVE_Flying if want else EMovementMode.MOVE_Walking
        )

    def pose(self) -> str:
        """The sprite stem the marine shows now (PLAY + frame letter), from replicated state only."""
        ps = self.doom_state()
        if ps is not None and ps.dead:
            if self.death_clock > 6 * 10 * TIC:
                return "PLAYN"
            return "PLAY" + "HIJKLM"[int(self.death_clock / (10 * TIC)) % 6]
        if ps is not None and ps.pain > 0:
            return "PLAYG"
        if ps is not None and ps.weapon_action != "" and ps.weapon_clock < 0.3:
            return "PLAYF"
        velocity = Actor.GetVelocity(self)
        if math.hypot(velocity.x, velocity.y) > 20:
            return "PLAY" + "ABCD"[int(self.clock / (4 * TIC)) % 4]
        return "PLAYA"

    def tick(self, delta_seconds: float) -> None:
        """Other players' marines are drawn as Doom sprites seen from the local camera."""
        mode = mode_now()
        if mode is None or not mode.loaded_map:
            return
        self.apply_noclip()
        local = Pawn.IsLocallyControlled(self)
        if local == self.sprite_shown:
            self.sprite_shown = not local
            SceneComponent.SetHiddenInGame(self.sprite, local, False)
        if local:
            return
        self.clock += delta_seconds
        ps = self.doom_state()
        self.death_clock = self.death_clock + delta_seconds if ps is not None and ps.dead else 0.0
        viewer = GameplayStatics.GetPlayerPawn(PlayerIndex=0)
        facing = -Actor.K2_GetActorRotation(self).yaw
        rotation = 1
        if viewer is not None:
            x, y = xy(self)
            vx, vy = xy(viewer)
            rotation = view_rotation(x, y, vx, vy, facing)
        stem = self.pose()
        if stem == self.view_stem and rotation == self.view_rotation:
            return
        self.view_stem = stem
        self.view_rotation = rotation
        key, flipped = sprite_view(mode.data, stem, rotation)
        if not key and stem == "PLAYN":
            key, flipped = sprite_view(mode.data, "PLAYL", rotation)
        if not key or (key == self.frame and flipped == self.flipped):
            return
        self.frame = key
        self.flipped = flipped
        show_sprite(self.sprite, mode, key, flipped, -54.8)


class DoomController(PlayerController):
    """Reads this machine's input and acts on the game mode."""

    yaw: float
    automated: bool

    def post_init(self) -> None:
        self.yaw = -90.0
        self.automated = False

    def begin_play(self) -> None:
        self.bShowMouseCursor = False

    def doom_state(self) -> DoomPlayerState:
        return cast(DoomPlayerState, self.PlayerState)

    def owner_notice(self, text: str, seconds: float) -> None:
        mode = mode_now()
        if mode is not None:
            mode.notice = text
            mode.notice_timer = seconds

    def owner_sound(self, key: str, volume: float) -> None:
        mode = mode_now()
        if mode is not None and mode.loaded_map:
            mode.play_sound(key, volume)

    def owner_warp(self, x: float, y: float, z: float, yaw: float) -> None:
        """The game mode moved this player's marine (start, respawn, teleporter): follow with the view."""
        self.yaw = yaw
        Controller.SetControlRotation(self, KismetMathLibrary.MakeRotator(0.0, 0.0, yaw))

    # -- input -----------------------------------------------------------------------------------------------
    # A client asks the server to act (Python's `to_server_*` calls); the network game is not ported yet, so the
    # branches for a machine without authority do nothing here.

    def tick(self, delta_seconds: float) -> None:
        mode = mode_now()
        player = cast(DoomMarine, Controller.K2_GetPawn(self))
        if (
            mode is None
            or not mode.loaded_map
            or player is None
            or self.automated
            or not Controller.IsLocalController(self)
        ):
            return
        ps = self.doom_state()
        if ps is None:
            return
        if mode.menu == "console":
            console.input_tick(mode, self)
            return
        if not mode.menu and PlayerController.WasInputKeyJustPressed(self, console.CONTROL_KEYS["F1"]):
            mode.menu = "console"
            if not mode.networked:
                MovementComponent.StopMovementImmediately(as_(CharacterMovementComponent, player.CharacterMovement))
            return
        if mode.menu:
            campaign.menu_input(mode, self)
            return
        if PlayerController.WasInputKeyJustPressed(self, KEYS["Escape"]):
            campaign.enter_menu(mode)
            return
        if not mode.networked:
            if PlayerController.WasInputKeyJustPressed(self, KEYS["F5"]):
                campaign.save_game(mode, 5)
            if PlayerController.WasInputKeyJustPressed(self, KEYS["F9"]):
                campaign.load_game(mode, 5)
                return
        if mode.won and PlayerController.WasInputKeyJustPressed(self, KEYS["Enter"]):
            if Actor.HasAuthority(self):
                campaign.advance(mode)
            return
        if not mode.networked and PlayerController.WasInputKeyJustPressed(self, KEYS["R"]):
            mode.restart()
        if PlayerController.WasInputKeyJustPressed(self, KEYS["Tab"]):
            mode.show_map = not mode.show_map
        if ps.dead or mode.won:
            return
        mx = PlayerController.GetInputMouseDelta(self).DeltaX
        self.yaw += mx * 1.2
        Controller.SetControlRotation(self, KismetMathLibrary.MakeRotator(0.0, 0.0, self.yaw))
        forward = float(PlayerController.IsInputKeyDown(self, KEYS["W"])) - float(
            PlayerController.IsInputKeyDown(self, KEYS["S"])
        )
        right = float(PlayerController.IsInputKeyDown(self, KEYS["D"])) - float(
            PlayerController.IsInputKeyDown(self, KEYS["A"])
        )
        yaw = math.radians(self.yaw)
        run = PlayerController.IsInputKeyDown(self, KEYS["LeftShift"])
        movement = as_(CharacterMovementComponent, player.CharacterMovement)
        movement.MaxWalkSpeed = RUN_SPEED if run else WALK_SPEED
        movement.MaxFlySpeed = RUN_SPEED if run else WALK_SPEED
        Pawn.AddMovementInput(player, KismetMathLibrary.MakeVector(math.cos(yaw), math.sin(yaw), 0.0), forward, False)
        Pawn.AddMovementInput(player, KismetMathLibrary.MakeVector(-math.sin(yaw), math.cos(yaw), 0.0), right, False)
        current = ps.weapon
        for key, weapon in WEAPON_KEYS.items():
            if PlayerController.WasInputKeyJustPressed(self, KEYS[key]):
                if key == "One" and "chainsaw" in ps.weapons:
                    weapon = "fist" if current == "chainsaw" else "chainsaw"
                if weapon in ps.weapons:
                    current = weapon
        for key, direction in SCROLL_KEYS.items():
            if PlayerController.WasInputKeyJustPressed(self, KEYS[key]):
                owned: list[str] = [weapon for weapon in WEAPON_CYCLE if weapon in ps.weapons]
                if owned:
                    index = owned.index(current) if current in owned else 0
                    current = owned[(index + direction) % len(owned)]
        if current != ps.weapon:
            if Actor.HasAuthority(self):
                ps.weapon = current
        held = PlayerController.IsInputKeyDown(self, KEYS["LeftMouseButton"])
        if Actor.HasAuthority(self):
            ps.fire_held = held
            if held:
                mode.fire(ps)
        if PlayerController.WasInputKeyJustPressed(self, KEYS["E"]):
            if Actor.HasAuthority(self):
                mode.use(ps)

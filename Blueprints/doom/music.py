from doom import dataset, pylib

MUSIC_VOLUME = 1.0


class DoomMusic(ActorComponent):
    """Original score: MIDI rendered to looping SoundWaves at import (FluidSynth), played as 2D audio."""

    audio: AudioComponent
    error: int
    current: str

    def ready(self) -> bool:
        """True while the music is playing."""
        return valid(self.audio) and AudioComponent.IsPlaying(self.audio)

    def play(self, filename: str) -> None:
        """Start the track of a "D_E1M1.mid" style name; the SoundWave loops (set at import)."""
        self.stop()
        self.current = filename
        name = filename[: len(filename) - 4] if filename.endswith(".mid") else filename
        sound = cast(SoundBase, pylib.load_object(dataset.CONTENT + "/music/" + name + "." + name))
        if sound is None:
            self.error = 1
            return
        self.error = 0
        self.audio = GameplayStatics.SpawnSound2D(Sound=sound, VolumeMultiplier=MUSIC_VOLUME)

    def stop(self) -> None:
        if valid(self.audio):
            AudioComponent.Stop(self.audio)
        self.audio = None

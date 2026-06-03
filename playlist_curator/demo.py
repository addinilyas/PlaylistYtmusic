from .models import PlaylistSource, Track


DEMO_SOURCES = [
    PlaylistSource("__demo_liked__", "Liked Videos (Demo)", 9),
    PlaylistSource("__demo_random__", "Campur Aduk Buat Nugas (Demo)", 6),
]

DEMO_TRACKS = {
    "__demo_liked__": [
        Track("demo-1", "Every Summertime", "NIKI", "Nicole", "Pop"),
        Track("demo-2", "From The Start", "Laufey", "Bewitched", "Jazz Pop"),
        Track("demo-3", "A Moment Apart", "ODESZA", "A Moment Apart", "Electronic"),
        Track("demo-4", "Do I Wanna Know?", "Arctic Monkeys", "AM", "Alternative Rock"),
        Track("demo-5", "Midnight City", "M83", "Hurry Up, We're Dreaming", "Electronic"),
        Track("demo-6", "505", "Arctic Monkeys", "Favourite Worst Nightmare", "Alternative Rock"),
        Track("demo-7", "Lowkey", "NIKI", "wanna take this downtown?", "Pop"),
        Track("demo-8", "Glue Song", "beabadoobee", "Glue Song", "Indie Pop"),
        Track("demo-9", "Coffee", "beabadoobee", "Coffee", "Indie Pop"),
    ],
    "__demo_random__": [
        Track("demo-10", "Heavy", "The Marías", "CINEMA", "Indie Pop"),
        Track("demo-11", "Sunset Lover", "Petit Biscuit", "Presence", "Electronic"),
        Track("demo-12", "Yellow", "Coldplay", "Parachutes", "Alternative Rock"),
        Track("demo-13", "Love Me Again", "V", "Layover", "R&B"),
        Track("demo-14", "After Dark", "Mr.Kitty", "Time", "Electronic"),
        Track("demo-15", "Nothing", "Bruno Major", "A Song For Every Moon", "R&B"),
    ],
}


def get_demo_tracks(source_id: str) -> list[Track]:
    return DEMO_TRACKS.get(source_id, DEMO_TRACKS["__demo_liked__"])


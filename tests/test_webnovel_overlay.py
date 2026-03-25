import unittest

from autonovel.webnovel_overlay import resolve_genre_profile


class WebNovelOverlayTests(unittest.TestCase):
    def test_resolve_genre_profile_supports_exact_alias(self) -> None:
        profile = resolve_genre_profile("古言权谋")
        self.assertEqual(profile["id"], "history-intrigue")

    def test_resolve_genre_profile_supports_keyword_match_for_compound_genre(self) -> None:
        profile = resolve_genre_profile("都市悬疑+规则怪谈")
        self.assertEqual(profile["id"], "rules-mystery")

    def test_resolve_genre_profile_supports_ascii_profile_key(self) -> None:
        profile = resolve_genre_profile("xianxia")
        self.assertEqual(profile["id"], "xianxia")


if __name__ == "__main__":
    unittest.main()

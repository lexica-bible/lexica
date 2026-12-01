"""The split helper-word refusal in the words build (build_words_from_abp._split_compounds, DESIGN 9.300-9.302).

Proves, on hand-made rows (no database, no feed):
  * Mat 25:21's shape: 'I will place you;' on σέ with a blank καθίστημι whose Strong's text has 'i.e.' - the
    refusal keeps the phrase whole and logs the refusal; with refuse_helpers=False the old cut comes back
    ('I' fronted onto καθίστημι, 'will place you;' left on σέ)
  * a content word handed over is never refused (σέ keeps 'you', καθίστημι takes 'place')
  * the backwards-pairing exemption: 'a blessing.' on ἐν with a blank εὐλογία is not refused, and the later
    swap still puts εὐλογία's number under 'blessing.'
  * the rule's word and number sets are the ones the 12/1 reads used (one definition)
  * the words-rebuild hold: a full build stops before touching anything
Run:  python tests/test_split_refusal.py
"""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_words_from_abp as BW                   # noqa: E402


def row(pos, eng, num):
    return (pos, eng, BW._head_word(eng) if eng else None, num, num, None, None, 0, "", "", None, None, None)


LEX = {"2525": {"appoint", "be", "conduct", "make", "ordain", "set", "to", "place", "down", "permanently", "i", "e",
                "figuratively", "designate", "constitute", "convoy"},
       "4571": {"thee", "thou", "x", "thy", "house"},
       "2129": {"a", "blessing", "bounty", "fair", "speech"},
       "1722": {"in", "by", "with", "among"}}


class SplitRefusal(unittest.TestCase):
    def mat(self):
        return [row(17, "many", "4183"), row(18, "I will place you;", "4571"), row(19, None, "2525"),
                row(20, "enter", "1525")]

    def test_mat_25_21_kept_whole_and_logged(self):
        rows, log = self.mat(), []
        BW._split_compounds(rows, LEX, ren={}, refusals=log)
        self.assertEqual([(r[0], r[1], r[3]) for r in rows],
                         [(17, "many", "4183"), (18, "I will place you;", "4571"), (19, None, "2525"),
                          (20, "enter", "1525")])
        self.assertEqual(log, [(18, 19, "I")])

    def test_refusal_off_is_the_old_cut(self):
        rows = self.mat()
        BW._split_compounds(rows, LEX, ren={}, refuse_helpers=False)
        self.assertEqual([(r[0], r[1], r[3]) for r in rows][1:3], [(18, "I", "2525"), (19, "will place you;", "4571")])

    def test_content_word_move_not_refused(self):
        lex = dict(LEX, **{"4571": {"thee", "thou", "you"}})
        rows, log = [row(0, "place you", "4571"), row(1, None, "2525")], []
        BW._split_compounds(rows, lex, ren={}, refusals=log)
        self.assertEqual(log, [])
        self.assertEqual(sorted((r[1], r[3]) for r in rows), [("place", "2525"), ("you", "4571")])

    def test_partial_refusal_keeps_phrase_in_order(self):
        # Act 24:23 shape: 'his own people' on the article, ἴδιος and αὐτοῦ blank. 'his' -> ἴδιος is refused;
        # 'own' -> αὐτοῦ (a function receiver) is not, but fronting it alone would read 'own | his people'.
        lex = {"2398": {"his", "acquaintance", "own", "private", "proper"}, "846": {"he", "it", "own", "same"},
               "3588": {"the", "this", "that", "one"}}
        rows, log = [row(13, "his own people", "3588"), row(14, None, "2398"), row(15, None, "846")], []
        BW._split_compounds(rows, lex, ren={}, refusals=log)
        self.assertEqual([(r[0], r[1], r[3]) for r in rows],
                         [(13, "his own people", "3588"), (14, None, "2398"), (15, None, "846")])
        self.assertEqual(log, [(13, 14, "his"), (13, 15, "own (kept with the phrase)")])
        rows = [row(13, "his own people", "3588"), row(14, None, "2398"), row(15, None, "846")]
        BW._split_compounds(rows, lex, ren={}, refuse_helpers=False)
        self.assertEqual([r[1] for r in sorted(rows)], ["his", "own", "people"])    # the old cut, in order

    def test_backwards_pairing_exempt(self):
        rows, log = [row(5, "a blessing.", "1722"), row(6, None, "2129")], []
        self.assertTrue(BW.split_move_refused("1722", "blessing.", "2129", "a", LEX, {}))
        self.assertTrue(BW._backwards_pair_fires("1722", "blessing.", "2129", "a", LEX))
        BW._split_compounds(rows, LEX, ren={}, refusals=log)
        self.assertEqual(log, [])
        BW._fix_backwards_pairing(rows, LEX)
        self.assertEqual(sorted((r[1], r[3]) for r in rows), [("a", "1722"), ("blessing.", "2129")])

    def test_sets_are_the_reads(self):
        import read_pool_cuts_20261130 as P
        import read_split_moves_20261130 as M
        self.assertEqual(BW.SPLIT_PRON_NUMS, P.PRON_NUMS)
        self.assertEqual(BW.SPLIT_FUNC_NUMS, P.FUNC_NUMS)
        self.assertEqual(BW.SPLIT_NEUTRAL, P.NEUTRAL)
        self.assertEqual(BW.SPLIT_PRON_WORDS, P.PRON_WORDS)
        self.assertEqual(BW.SPLIT_HELPER_WORDS, P.FW_EN)
        self.assertEqual(BW.SPLIT_CASE_WORDS, M.CASE)

    def test_rebuild_hold_stops_a_full_build(self):
        self.assertTrue(BW.REBUILD_HOLD)
        buf = io.StringIO()
        with mock.patch.object(sys, "argv", ["build_words_from_abp.py", "no_such.db", "no_such_scrape.db"]), \
                mock.patch.object(BW, "run", side_effect=AssertionError("run() must not be reached")), \
                contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
            BW.main()
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("STOP: words rebuild on hold", buf.getvalue())


if __name__ == "__main__":
    unittest.main()

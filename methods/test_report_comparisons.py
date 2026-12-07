"""Regression checks for plausible scientific transcription errors in the final case."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"skill/synthesis-report/scripts"))
from fresh_report import NarrativeError, compact_evidence, verify_comparisons


class ReportComparisons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evidence = compact_evidence(ROOT)
        cls.prose = {
            "합성 경로": "CHEMBL3471843에서 직접 완결 경로는 4단계다. 중간체의 경로를 연결하면 총 8단계다.",
            "반응 조건": "1단계에서 ASKCOS FP는 DMF, HATU, DIPEA와 301.96 K를 제안했다. Parrot은 DCM, EDC, HOBt를 제안했다. 2단계 ASKCOS FP 온도는 290.87 K이다. Parrot은 온도를 제안하지 않았다. HATU와 EDC를 비교할 자료 3,884건에서 같은 산은 0건, 같은 아민도 0건이었다.",
            "수율과 한계": "DRFP-RF 전체 225건에서 MAE 20.80%p, 결정계수 0.232였다. 중복 74건을 제외한 151건에서 MAE는 22.88%p, R²는 0.103이었다.",
        }

    def test_valid_comparisons(self):
        verify_comparisons(self.prose, self.evidence)
        grouped = self.prose["반응 조건"].replace("같은 산은 0건, 같은 아민도 0건", "같은 산과 같은 아민은 각각 0건")
        verify_comparisons({**self.prose, "반응 조건":grouped}, self.evidence)
        repeated = self.prose["수율과 한계"].replace("중복 74건", "전체 225건의 MAE는 20.80%p, R²는 0.232였다. 중복 74건")
        verify_comparisons({**self.prose, "수율과 한계":repeated}, self.evidence)
        repeated += " 전체 225건은 MAE 20.80%p, R² 0.232였고 잔여 151건은 MAE 22.88%p, R² 0.103이었다."
        verify_comparisons({**self.prose, "수율과 한계":repeated}, self.evidence)

    def test_other_benchmark_between_two_drfp_statements(self):
        extra = (" Yield-BERT는 별도 자료 1,188건에서 MAE 4.23%p, 결정계수 0.949였다. "
                 "DRFP-RF의 전체 225건은 MAE 20.80%p, R² 0.232였다.")
        report = {**self.prose, "수율과 한계": self.prose["수율과 한계"] + extra}
        verify_comparisons(report, self.evidence)
        report["수율과 한계"] = self.prose["수율과 한계"] + extra.replace("20.80","22.88")
        with self.assertRaises(NarrativeError):
            verify_comparisons(report, self.evidence)

    def test_wrong_associations(self):
        for section, a, b in [
            ("합성 경로","4단계","8단계"),
            ("수율과 한계","0.232","0.103"),
            ("수율과 한계","20.80","22.88"),
            ("수율과 한계","74건","151건"),
            ("반응 조건","301.96 K","290.87 K"),
            ("반응 조건","HATU","EDC"),
            ("반응 조건","DMF","DCM"),
        ]:
            with self.subTest(section=section, a=a, b=b), self.assertRaises(NarrativeError):
                wrong = self.prose[section].replace(a,"@").replace(b,a).replace("@",b)
                verify_comparisons({**self.prose,section:wrong}, self.evidence)

    def test_false_or_missing_measurements(self):
        for a,b in [("같은 산은 0건","같은 산은 10건"),("같은 아민도 0건","같은 아민도 3건"),
                    ("온도는 290.87 K","온도는 미출력"),("ASKCOS FP 온도는 290.87 K","Parrot은 290.87 K")]:
            with self.subTest(change=b), self.assertRaises(NarrativeError):
                verify_comparisons({**self.prose,"반응 조건":self.prose["반응 조건"].replace(a,b)}, self.evidence)


if __name__ == "__main__":
    unittest.main()

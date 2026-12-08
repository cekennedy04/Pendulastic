// Headless check of the designer: every MAS preset and one parameter target, each movement written out so
// test_designer.py can rescore it with the Python scorer. Usage: SelfTest.exe <out dir> [player file to score]
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;

namespace Pendulastic
{
    static class SelfTest
    {
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        static void Write(string dir, string name, DesignResult r, StringBuilder summary)
        {
            var m = r.Movement; var sb = new StringBuilder();
            for (int i = 0; i < m.KneeT.Length; i++) sb.Append(m.KneeT[i].ToString("R", Inv)).Append(',').Append(m.KneeDeg[i].ToString("R", Inv)).Append('\n');
            File.WriteAllText(Path.Combine(dir, name + "_knee.csv"), sb.ToString());
            sb.Length = 0;
            for (int i = 0; i < m.RigT.Length; i++) sb.Append(m.RigT[i].ToString("F4", Inv)).Append(',').Append(m.RigDeg[i].ToString("F4", Inv)).Append('\n');
            File.WriteAllText(Path.Combine(dir, name + "_rig.csv"), sb.ToString());
            double peak = 0; foreach (double d in m.RigDeg) peak = Math.Max(peak, Math.Abs(d));
            var x = r.Metrics; double v;
            summary.AppendLine(string.Join(",", new[] { name,
                x.Pt7.HasValue ? x.Pt7.Value.ToString("R", Inv) : "", x.Interpretable ? "1" : "0", x.Zone, x.Mas,
                x.Values.TryGetValue("R2n", out v) ? v.ToString("R", Inv) : "", x.Values.TryGetValue("N", out v) ? v.ToString("R", Inv) : "",
                peak.ToString("R", Inv), m.ReleaseT.ToString("R", Inv), r.Knobs == null ? "" : r.Knobs.Damping.ToString("R", Inv) }));
        }

        static PublishedParams Pub(double r2n, double n, double phi, double wmax, double wmin, double f, double area)
        {
            var p = new PublishedParams();
            p.R2n = r2n; p.N = n; p.phi_max_rad = phi; p.omega_max_rad_s = wmax; p.omega_min_rad_s = wmin; p.f = f; p.area_pct = area;
            return p;
        }

        static bool Near(double a, double b) { return Math.Abs(a - b) <= 1e-12; }

        /// <summary>Direct checks of the published score (PopovicScore, eq. 1 of Popovic-Maneski 2018), on numbers
        /// worked by hand as tests/test_popovic_pt_score.py does. Returns the failures; empty when all pass.</summary>
        static List<string> PublishedScoreChecks()
        {
            var bad = new List<string>();
            if (PopovicScore.FormulaId != "popovic2018-eq1") bad.Add("formula id");
            if (string.Join(",", PopovicScore.Keys) != "R2n,N,phi_max_rad,omega_max_rad_s,omega_min_rad_s,f,area_pct") bad.Add("key order");
            var hr = PopovicScore.HealthyRef;
            if (hr.R2n != 0.9285 || hr.N != 5.0333 || hr.phi_max_rad != 0.6486 || hr.omega_max_rad_s != 5.2490
                || hr.omega_min_rad_s != -4.0946 || hr.f != 0.9072 || hr.area_pct != 22.8475) bad.Add("healthy reference constants");
            // healthy scores 0, against the test reference and against the built-in one
            PublishedParams h = Pub(1.0, 7.0, 0.5, 6.0, -5.0, 1.0, 10.0);
            if (PopovicScore.Score(h, h) != 0.0) bad.Add("healthy vs itself is not 0");
            if (PopovicScore.Score(hr) != 0.0) bad.Add("HealthyRef vs itself is not 0");
            // halving each relative parameter costs 0.5/7 per term; the area term is (80 - 10) / 700 = 0.1
            PublishedParams s = Pub(0.5, 3.5, 0.25, 3.0, -2.5, 0.5, 80.0);
            double[] terms = PopovicScore.Terms(s, h);
            if (terms.Length != 7) bad.Add("seven terms");
            for (int i = 0; i < 6 && i < terms.Length; i++)
                if (!Near(terms[i], 0.5 / 7)) bad.Add("term " + PopovicScore.Keys[i] + " = " + terms[i].ToString("R", Inv) + ", not 0.5/7");
            if (terms.Length == 7 && !Near(terms[6], 0.1)) bad.Add("area term = " + terms[6].ToString("R", Inv) + ", not 0.1");
            if (!Near(PopovicScore.Score(s, h), 6 * 0.5 / 7 + 0.1)) bad.Add("score is not the sum of the terms");
            // two-sided
            PublishedParams above = Pub(1.0, 9.0, 0.5, 6.0, -5.0, 1.2, 10.0), below = Pub(1.0, 5.0, 0.5, 6.0, -5.0, 0.8, 10.0);
            if (!Near(PopovicScore.Score(above, h), PopovicScore.Score(below, h)) || !(PopovicScore.Score(above, h) > 0)) bad.Add("terms are not two-sided");
            // a zero healthy value is an error, not a silent zero
            bool threw = false;
            try { PopovicScore.Terms(h, Pub(1.0, 7.0, 0.5, 6.0, -5.0, 0.0, 10.0)); } catch (ArgumentException) { threw = true; }
            if (!threw) bad.Add("zero healthy f did not throw");
            // the subject value is the mean of its trials
            PublishedParams m = PopovicScore.MeanParams(new[] { Pub(1.0, 6.0, 0.5, 6.0, -5.0, 1.0, 10.0), h, Pub(1.0, 8.0, 0.5, 6.0, -5.0, 1.0, 10.0) });
            if (m == null || m.N != 7.0 || m.R2n != 1.0 || m.area_pct != 10.0) bad.Add("mean of trials");
            if (PopovicScore.MeanParams(new PublishedParams[0]) != null) bad.Add("mean of no trials is not null");
            // state thresholds
            if (PopovicScore.MinTrialsForBand != 3 || PopovicScore.ControlRangeMax != 0.25) bad.Add("band constants");
            if (PopovicScore.State(0.10, 2) != "provisional" || PopovicScore.State(0.90, 0) != "provisional") bad.Add("state: fewer than 3 trials");
            if (PopovicScore.State(0.10, 3) != "within_control_range") bad.Add("state: 0.10 on 3 trials");
            if (PopovicScore.State(0.25, 3) != "within_control_range") bad.Add("state: 0.25 is inside");
            if (PopovicScore.State(0.2500001, 3) != "outside_control_range" || PopovicScore.State(0.90, 5) != "outside_control_range") bad.Add("state: above 0.25");
            // a scored curve carries the parameters, the terms and their sum
            var mv = Designer.Evaluate(new Knobs()).Movement;
            PtResult r = PtScore.ScoreAngle(mv.KneeT, mv.KneeDeg, mv.ReleaseT);
            if (r.Published == null || r.PublishedTerms == null || !r.PublishedScore.HasValue) bad.Add("a scored curve has no published score");
            else if (r.PublishedScore.Value != PopovicScore.Score(r.Published) || !(r.Published.N >= 1) || !(r.Published.omega_max_rad_s > 0)
                     || !(r.Published.omega_min_rad_s < 0) || !(r.Published.N_no_window >= r.Published.N)) bad.Add("published values of the default design");
            return bad;
        }

        static int Main(string[] args)
        {
            string dir = args[0]; Directory.CreateDirectory(dir);
            List<string> pubBad = PublishedScoreChecks();
            if (pubBad.Count > 0)
            {
                foreach (string b in pubBad) Console.WriteLine("FAIL published score: " + b);
                return 3;
            }
            if (args.Length > 1)
            {
                // file mode: score a player file the way Open file... does (PendulumModel.FromRigFile) and stop
                double[] ft, fsp;
                GuardReport bad = RigGuard.Parse(File.ReadAllLines(args[1]), out ft, out fsp);
                if (bad != null) { Console.WriteLine("not loaded: " + bad.Reason); return 2; }
                GuardReport fg = RigGuard.Check(ft, fsp, RigGuard.HardLimitDeg);
                Metrics fm = Scoring.Score(PendulumModel.FromRigFile(ft, fsp));
                double a0;
                File.WriteAllText(Path.Combine(dir, "file.csv"), "pt7,interpretable,mas,A0_deg,guard_ok,predicted_peak_deg\n"
                    + string.Join(",", new[] { fm.Pt7.HasValue ? fm.Pt7.Value.ToString("R", Inv) : "", fm.Interpretable ? "1" : "0", fm.Mas,
                        fm.Values.TryGetValue("A0_deg", out a0) ? a0.ToString("R", Inv) : "", fg.Ok ? "1" : "0",
                        fg.PredictedPeakDeg.ToString("R", Inv) }) + "\n");
                return 0;
            }
            var summary = new StringBuilder("name,pt7,interpretable,zone,mas,R2n,N,peak_rig_deg,release_t,damping\n");
            var sw = System.Diagnostics.Stopwatch.StartNew();
            foreach (string g in Designer.Grades) Write(dir, "mas_" + g.Replace("+", "p"), Designer.ForGrade(g, new Knobs()), summary);
            var t = new Dictionary<string, double> { { "R2n", 0.6 }, { "N", 3.0 } };
            Write(dir, "params_R2n0.6_N3", Designer.ForParams(t, new Knobs()), summary);
            Write(dir, "healthy_default", Designer.Evaluate(new Knobs()), summary);
            // the published severity axis by lambda (DeGroote.cs), to axis.csv: played 1:1 (axis_*), where
            // test_designer.py holds the trace and its score to neuromech.model_rt and the library's expected
            // values, and lambda 1.4 at the default 0.70 scale (lam_1.4), the swing the rig can actually play
            var axis = new StringBuilder("name,pt7,interpretable,zone,mas,R2n,N,peak_rig_deg,release_t,damping\n");
            foreach (double lam in new[] { 1.0, 1.2, 1.4 })
                Write(dir, "axis_" + lam.ToString("F1", Inv), Designer.ForLambda(lam, new Knobs { Scale = 1.0 }), axis);
            Write(dir, "lam_1.4", Designer.ForLambda(1.4, new Knobs()), axis);
            File.WriteAllText(Path.Combine(dir, "axis.csv"), axis.ToString());
            double pl, pp; Designer.RisingBranchPeak(out pl, out pp);
            var d14 = Designer.ForLambda(1.4, new Knobs());
            GuardReport g14 = RigGuard.Check(d14.Movement.RigT, d14.Movement.RigDeg, RigGuard.HardLimitDeg);
            GuardReport g11 = RigGuard.Check(Designer.ForLambda(1.4, new Knobs { Scale = 1.0 }).Movement.RigT,
                                             Designer.ForLambda(1.4, new Knobs { Scale = 1.0 }).Movement.RigDeg, RigGuard.HardLimitDeg);
            var scaled = Designer.ScaledToLimit(Designer.ForLambda(1.4, new Knobs { Scale = 1.0 }), RigGuard.HardLimitDeg, 0.2);
            File.WriteAllText(Path.Combine(dir, "axis_facts.csv"),
                "peak_lam,peak_pt7,rest_deg,ok_x070,pred_x070,ok_x1,scaled_to\n" + string.Join(",", new[] {
                    pl.ToString("R", Inv), pp.ToString("R", Inv), DeGroote.PassiveRestDeg.ToString("R", Inv),
                    g14.Ok ? "1" : "0", g14.PredictedPeakDeg.ToString("R", Inv), g11.Ok ? "1" : "0",
                    scaled == null ? "" : scaled.Knobs.Scale.ToString("R", Inv) }) + "\n");
            Console.WriteLine(d14.Note);
            File.WriteAllText(Path.Combine(dir, "summary.csv"), summary.ToString());
            Console.WriteLine(summary.ToString());
            Console.WriteLine("seconds " + sw.Elapsed.TotalSeconds.ToString("F1", Inv));
            return 0;
        }
    }
}

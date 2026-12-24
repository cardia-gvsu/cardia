// About and Help (PLAN.md §1g, §11a item 7): what Cardia is, how to use it, why a slice is flagged,
// questions people ask, shortcuts, what's new, how to cite it, and the credits and licences. Works
// without the engine, like Learn.

import { useContext, useState } from 'react';
import { href } from '../lib/router';
import { DISAGREE_PP } from '../lib/report';
import { PUBLIC_UPLOAD_NOTICE, isPublicSite } from '../lib/site';
import { SHORTCUTS } from '../lib/shortcuts';
import { startTour } from '../lib/tour';
import { useTitle } from '../lib/hooks';
import { AppContext } from '../state';
import { CREDITS, type RealHeartKind } from '../heart3d/credits';

const FLAGS: { flag: string; title: string; means: string; todo: string }[] = [
  {
    flag: 'many_unsure',
    title: 'Method A is unsure about more than 15% of the muscle',
    means:
      'For many pixels the neural network’s most likely answer had a probability under 0.6. Tissue between dead and living, uneven staining, shadows and blur cause it.',
    todo: 'Look at the slice’s probability heatmap. If shadows or glare cover the slice, rescan it flat and evenly lit. Compare with Methods B and C before relying on the number.',
  },
  {
    flag: 'methods_disagree',
    title: `The methods are ${DISAGREE_PP} points or more apart`,
    means:
      'Cardia compares the highest and the lowest of the three methods’ dead percentages. On the 30 study slices they stay within 15 points of each other, so a gap this wide means the slice is unlike the ones Cardia learned from and at least one method is badly wrong on it. Cardia cannot tell which.',
    todo: 'Don’t rely on any of the numbers yet. Open the slice, compare the dead maps with the scan by eye, and trace the slice by hand if it matters to your result.',
  },
  {
    flag: 'unvalidated_input',
    title: 'Unlike the scans Cardia was checked on',
    means:
      'Cardia learned from, and was tested on, small TIFF scans. PNG and JPG files are analysed the same way, and very large images are shrunk first, but nobody has checked how much either moves the result.',
    todo: 'Scan as TIFF, one slice per file, where you can. Otherwise treat the result as approximate.',
  },
  {
    flag: 'no_weight',
    title: 'No slice weight',
    means:
      'Without a weight Cardia cannot give the dead mass in mg, and the heart’s percentage weights slices by tissue area instead of by weight.',
    todo: 'Type the weight on the heart’s page, or name the scan like 206IS89mg.tif so the weight is read from the name.',
  },
];

const FAQ: { q: string; a: string }[] = [
  {
    q: 'Why does every heart have three results?',
    a: 'One gives the number, two check it. Method A, a neural network (U-Net), is the main result. Method B, boosted decision trees, learned from the same tracings in a different way. Method C is a fixed colour rule with no machine learning: it is the score the other two have to beat, and never the result. When the three are 30 points or more apart on a slice, Cardia warns you. Learn module 10 explains them.',
  },
  {
    q: 'How good are the numbers?',
    a: 'Cardia was tested on hearts it had not seen: it trained on seven of the eight study hearts, measured the eighth, and did this for every heart. Method A’s dead % was on average 1.8 percentage points from the tracings per heart, Method B’s 2.8 and Method C’s 3.6. Its worst heart (208) read about 6.6 points too high, because border and connective tissue were called dead. The U-Net joined the test as a comparison only, and was promoted after its first score had been seen. Eight hearts from one lab is a small test, so expect larger errors on scans from other labs.',
  },
  {
    q: 'What are the tracings Cardia learned from?',
    a: 'AI-assisted tracings of the 30 study slices, each traced three to five times and combined. No expert has checked them, so Cardia can claim that it agrees with AI-assisted tracing, not that it is right. No hand tracings of these slices were available.',
  },
  {
    q: 'My hand tracing gives a different number. Which is right?',
    a: 'Neither is certain. Hand tracing differs between people and between days; Cardia gives the same number for the same scan every time, but its methods have known limits. Cutting out and weighing the pale tissue is no gold standard either: the 2009 study Cardia’s hearts come from found that it overestimates the infarct, and that tracing scans appears better. Learn modules 8 and 9 compare the methods.',
  },
  {
    q: 'What do “border”, “range” and “unsure” mean?',
    a: 'Border is the tissue between dead and living, usually pale pink. It is reported beside the dead tissue and never inside it. The range runs from dead tissue alone to dead and border together. Unsure (Methods A and B) means the most likely answer for a pixel had a probability under 0.6. Method C marks neither.',
  },
  {
    q: 'Does my data leave this computer?',
    // On the public site it does: say so (lib/site.ts).
    a: isPublicSite()
      ? `Yes. This is the public site: there is no sign-in. ${PUBLIC_UPLOAD_NOTICE} To keep scans on your own computer, run Cardia there instead.`
      : 'Not unless you turn on cloud sync and sign in. The engine runs on this computer and listens only to it. With sync on, the library goes to your workspace; original scans go only if the workspace opts in.',
  },
  {
    q: 'How do I move my library to another computer?',
    a: 'Settings → Backup and restore: download a backup on one computer and restore it on the other. Restoring adds hearts and never overwrites. With cloud sync, signing in on both computers does it for you.',
  },
  {
    q: 'Which files can I analyse?',
    a: 'TIFF scans of TTC-stained short-axis slices, one slice per file, ideally named like 206IS89mg.tif (heart 206, 89 mg). PNG and JPG work but are marked as unvalidated.',
  },
  {
    q: 'Can Cardia be used for patients?',
    a: 'No. It is a research tool for TTC-stained guinea pig heart slices. It does not diagnose anyone.',
  },
];

const NEW: { version: string; items: string[] }[] = [
  {
    version: 'Pipeline 2.0.0',
    items: [
      'New methods, built from scratch and tested on hearts they had not seen: a U-Net (Method A), boosted trees (Method B) and a refitted colour rule (Method C, a check).',
      'Border tissue is reported beside dead tissue, and fat, valves and vessels are no longer counted as muscle.',
      'Hearts measured by Cardia v1 are measured again when the engine starts. Their numbers change; exports made before keep the old ones.',
    ],
  },
  {
    version: 'Engine API 0.6.0',
    items: ['A walkthrough of one real analysis on a demo heart from the study set: start it here or from an empty library.'],
  },
  {
    version: 'Engine API 0.5.0',
    items: [
      'Cloud sync: your library and Learn progress on every computer you sign in on, and lab workspaces (off until the lab’s cloud project is set up).',
      'This Help page, with keyboard shortcuts.',
    ],
  },
  {
    version: 'Engine API 0.4.0',
    items: [
      'Backup and restore of the whole library as one file.',
      'Each heart’s report places it among the study hearts measured the same way.',
      'Learn: all twelve modules (drafts), the weighing (gravimetric) method, and the heart in 3D with a switch to the redrawn 2D diagram.',
    ],
  },
  {
    version: 'Engine API 0.3.0',
    items: ['Slice and heart reports, CSV and ZIP export, the Methods paragraph, and printing the report as a PDF.'],
  },
];

export function HelpScreen() {
  useTitle('Help');
  const app = useContext(AppContext);
  const pipeline = app?.info.pipeline_version;
  const api = app?.info.api_version;
  const [year] = useState(() => new Date().getFullYear());
  return (
    <div className="stack loose help">
      <div className="page-head">
        <div>
          <h1>About and help</h1>
          <p className="subtitle">
            Cardia measures dead tissue (the infarct) in scans of TTC-stained guinea pig heart slices with a neural network,
            checks it with two simpler methods, and teaches the science behind it in Learn.
          </p>
        </div>
      </div>
      <p className="note warn">
        A research tool for guinea pig hearts in the lab. It does not diagnose anyone, and its results are not medical advice.
      </p>

      <nav className="card" aria-label="On this page">
        <ul className="help-toc">
          {[
            ['start', 'Getting started'],
            ['flags', 'Why was my slice flagged?'],
            ['faq', 'Questions'],
            ['shortcuts', 'Keyboard shortcuts'],
            ['new', 'What’s new'],
            ['cite', 'How to cite Cardia'],
            ['credits', 'Credits and licences'],
          ].map(([id, label]) => (
            <li key={id}>
              <a href="#/help" onClick={(e) => (e.preventDefault(), document.getElementById(id)?.scrollIntoView({ block: 'start' }))}>
                {label}
              </a>
            </li>
          ))}
        </ul>
      </nav>

      <section id="start" className="card stack" aria-labelledby="start-title">
        <h2 id="start-title">Getting started</h2>
        <div className="note info row between">
          <span>
            <strong>The walkthrough</strong> takes you through one real analysis on a demo heart from the study set: import,
            processing, the report, a slice’s layers and export. Two or three minutes. It opens by itself the first time you
            open the lab; start it here whenever you like.
          </span>
          {app ? (
            <button type="button" className="button primary small" onClick={startTour}>
              Start the walkthrough
            </button>
          ) : (
            <span className="fine">It needs the engine running.</span>
          )}
        </div>
        <ol className="help-steps">
          <li>
            {isPublicSite() ? (
              <>
                <strong>Nothing to install</strong>: this is the public site. Scans you add are uploaded to the Cardia server and
                join a library every visitor can see, so don&apos;t add anything private.
              </>
            ) : (
              <>
                <strong>Start the engine</strong> on this computer and open the link it prints. The analysis runs here; scans
                leave the computer only if you turn on cloud sync and your workspace opts in to scans.
              </>
            )}
          </li>
          <li>
            <strong>
              <a href={href({ name: 'import' })}>New analysis</a>
            </strong>
            : drop the scans of one or more hearts, apex to base. Names like <code>206IS89mg.tif</code> give the heart and the
            weight; type what a name lacks.
          </li>
          <li>
            <strong>Wait a few seconds a slice</strong> (about 4 s each on a laptop). Each finished
            slice is filed into its heart.
          </li>
          <li>
            <strong>Read the heart’s report</strong>: all three methods, the apex-to-base strip, quality, context against the study
            hearts, and the Methods paragraph for your paper. Open any slice to see its layers.
          </li>
          <li>
            <strong>Export</strong>: print or save as PDF, a CSV per slice or per heart, or everything as a ZIP with checksums.
          </li>
        </ol>
        <p className="muted">
          New to hearts or to TTC? <a href={href({ name: 'learn' })}>Learn</a> goes from no biology at all to how Cardia measures.
        </p>
      </section>

      <section id="flags" className="card stack" aria-labelledby="flags-title">
        <h2 id="flags-title">Why was my slice flagged?</h2>
        <p className="muted">A flag lowers the slice’s confidence. It never changes the numbers; it tells you how far to trust them.</p>
        <dl className="help-flags">
          {FLAGS.map((f) => (
            <div key={f.flag}>
              <dt>{f.title}</dt>
              <dd>
                <p>{f.means}</p>
                <p>
                  <strong>What to do:</strong> {f.todo}
                </p>
              </dd>
            </div>
          ))}
        </dl>
        <p className="fine">
          Confidence is high with no reasons, medium with one and low with two or more (a proposal until the team agrees the rule).
        </p>
      </section>

      <section id="faq" className="card stack" aria-labelledby="faq-title">
        <h2 id="faq-title">Questions</h2>
        {FAQ.map((f) => (
          <div key={f.q} className="stack tight">
            <h3>{f.q}</h3>
            <p>{f.a}</p>
          </div>
        ))}
      </section>

      <section id="shortcuts" className="card stack" aria-labelledby="shortcuts-title">
        <h2 id="shortcuts-title">Keyboard shortcuts</h2>
        <p className="muted">Single keys, anywhere except while typing in a field.</p>
        <table className="table compact">
          <tbody>
            {SHORTCUTS.map((s) => (
              <tr key={s.keys}>
                <th scope="row">
                  <kbd>{s.keys}</kbd>
                </th>
                <td>{s.what}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section id="new" className="card stack" aria-labelledby="new-title">
        <h2 id="new-title">What’s new</h2>
        {NEW.map((n) => (
          <div key={n.version} className="stack tight">
            <h3>{n.version}</h3>
            <ul className="help-list">
              {n.items.map((i) => (
                <li key={i}>{i}</li>
              ))}
            </ul>
          </div>
        ))}
        {api && (
          <p className="fine">
            The engine here runs API {api} and analysis pipeline {pipeline}.
          </p>
        )}
      </section>

      <section id="cite" className="card stack" aria-labelledby="cite-title">
        <h2 id="cite-title">How to cite Cardia</h2>
        <p>
          Give the pipeline version and model files you used: every heart’s report has a Methods paragraph with both, ready to
          paste. Until the team publishes a paper, cite the software as:
        </p>
        <p className="methods-text">
          Kunal P, Gupta M. Cardia: automated infarct measurement in TTC-stained heart slices, analysis pipeline{' '}
          {pipeline ?? '(version)'}. Software, {year}.
        </p>
      </section>

      <section id="credits" className="card stack" aria-labelledby="credits-title">
        <h2 id="credits-title">Credits and licences</h2>
        <p>
          Made by Prince Kunal and Melove Gupta, with the GVSU lab whose TTC-stained guinea pig slices it was built
          and checked on.
        </p>
        <p className="muted">
          The 2D heart diagrams, the slices and the parts that light up in lessons were drawn in code by the team. The lessons cite
          their sources and are drafts until a cardiology or physiology teacher has reviewed them.
        </p>
        <h3>3D heart models</h3>
        <ul className="help-list">
          {(Object.keys(CREDITS) as RealHeartKind[]).map((k) => (
            <li key={k}>
              This work is based on “<a href={CREDITS[k].url}>{CREDITS[k].title}</a>” by {CREDITS[k].author}, licensed under{' '}
              <a href="http://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Compressed for the web; otherwise unchanged.
            </li>
          ))}
        </ul>
        <h3>Open-source software</h3>
        <ul className="help-list">
          <li>
            App: React (MIT), three.js (MIT), React Three Fiber (MIT), Lenis (MIT), fflate (MIT), Vite (MIT). Fonts: Fraunces,
            Instrument Sans, JetBrains Mono and Bricolage Grotesque (SIL Open Font License).
          </li>
          <li>
            Engine: FastAPI (MIT), Uvicorn (BSD-3-Clause), NumPy, SciPy, pandas, scikit-learn, scikit-image and joblib
            (BSD-3-Clause), OpenCV (Apache-2.0), Pillow (MIT-CMU), python-multipart (Apache-2.0).
          </li>
        </ul>
      </section>
    </div>
  );
}

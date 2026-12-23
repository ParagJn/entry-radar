import { GLOSSARY } from '../glossary'

/** Plain-English definitions for every term the app uses. */
export default function Glossary({ openGroups = ['The basics', 'Protecting your money'] }: { openGroups?: string[] }) {
  return (
    <section className="card glossary" aria-labelledby="glossary-h">
      <h2 id="glossary-h">Learn the words</h2>
      <p className="sub">
        Everything on this page, explained simply. Understanding these terms matters more than any single signal.
      </p>
      <div className="glossary-groups">
        {GLOSSARY.map((g) => (
          <details key={g.title} className="glossary-group" open={openGroups.includes(g.title)}>
            <summary>
              <span className="glossary-title">{g.title}</span>
              <span className="muted tiny">{g.blurb}</span>
            </summary>
            <dl className="glossary-list">
              {g.terms.map((t) => (
                <div key={t.term} data-term={t.term}>
                  <dt>{t.term}</dt>
                  <dd>
                    {t.meaning}
                    {t.example && <span className="glossary-eg"> Example: {t.example}</span>}
                  </dd>
                </div>
              ))}
            </dl>
          </details>
        ))}
      </div>
    </section>
  )
}

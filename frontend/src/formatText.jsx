// SkyDesk's replies are plain text with a little Markdown: **bold**, "- " bullet lines,
// tables ("| a | b |" lines) and line breaks. This turns just those into React elements.
// It never inserts HTML, so nothing in a reply can run as code in the page.

function bold(line, key) {
  return line.split(/\*\*(.+?)\*\*/g).map((part, i) =>
    i % 2 === 1 ? <strong key={`${key}-${i}`}>{part}</strong> : part)
}

const cells = (line) => line.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim())
const isDivider = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line)

export default function formatText(text) {
  const blocks = []
  let bullets = []
  let rows = []
  const flushBullets = () => {
    if (bullets.length) blocks.push(<ul key={`ul-${blocks.length}`}>{bullets}</ul>)
    bullets = []
  }
  const flushTable = () => {
    if (rows.length) {
      const [head, ...body] = rows
      blocks.push(
        <div className="table-wrap" key={`t-${blocks.length}`}>
          <table>
            <thead><tr>{head.map((c, i) => <th key={i}>{bold(c, i)}</th>)}</tr></thead>
            <tbody>
              {body.map((row, r) => (
                <tr key={r}>{row.map((c, i) => <td key={i}>{bold(c, `${r}-${i}`)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
    }
    rows = []
  }
  text.split('\n').forEach((line, i) => {
    if (line.trim().startsWith('|')) {
      flushBullets()
      if (!isDivider(line)) rows.push(cells(line))
      return
    }
    flushTable()
    const item = line.match(/^\s*[-*•]\s+(.*)$/)
    if (item) {
      bullets.push(<li key={i}>{bold(item[1], i)}</li>)
    } else {
      flushBullets()
      if (line.trim()) blocks.push(<p key={i}>{bold(line, i)}</p>)
    }
  })
  flushBullets()
  flushTable()
  return blocks
}

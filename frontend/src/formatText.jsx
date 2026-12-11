// SkyDesk's replies are plain text with a little Markdown: **bold**, "- " bullet lines and
// line breaks. This turns just those into React elements. It never inserts HTML, so nothing
// in a reply can run as code in the page.

function bold(line, key) {
  return line.split(/\*\*(.+?)\*\*/g).map((part, i) =>
    i % 2 === 1 ? <strong key={`${key}-${i}`}>{part}</strong> : part)
}

export default function formatText(text) {
  const blocks = []
  let bullets = []
  const flush = () => {
    if (bullets.length) blocks.push(<ul key={`ul-${blocks.length}`}>{bullets}</ul>)
    bullets = []
  }
  text.split('\n').forEach((line, i) => {
    const item = line.match(/^\s*[-*•]\s+(.*)$/)
    if (item) {
      bullets.push(<li key={i}>{bold(item[1], i)}</li>)
    } else {
      flush()
      if (line.trim()) blocks.push(<p key={i}>{bold(line, i)}</p>)
    }
  })
  flush()
  return blocks
}

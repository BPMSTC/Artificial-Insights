#!/usr/bin/env python3
"""
Generate newsletter HTML from structured markdown notes.
Creates both the issue page and sources page.

Usage:
    python generate_newsletter.py meeting-notes/cop\ 012926.md
"""

import html
from html import escape as html_escape
import re
import sys
import os
from datetime import datetime
from pathlib import Path


def parse_markdown(content: str) -> dict:
    """Parse structured markdown into a dictionary of sections and items."""
    data = {
        'issue_date': '',
        'issue_number': '',
        'title': 'Artificial Insights',
        'sections': {}
    }
    
    # Extract header info
    date_match = re.search(r'^Issue Date:\s*(.+)$', content, re.MULTILINE)
    if date_match:
        data['issue_date'] = date_match.group(1).strip()
    
    number_match = re.search(r'^Issue Number:\s*(.+)$', content, re.MULTILINE)
    if number_match:
        data['issue_number'] = number_match.group(1).strip()
    
    title_match = re.search(r'^Title:\s*(.+)$', content, re.MULTILINE)
    if title_match:
        data['title'] = title_match.group(1).strip()
    
    # Define section names to look for
    section_names = [
        'Quick Scan',
        'The Feed', 
        'Tool Drop',
        'The Breakdown',
        'Field Notes',
        'Ed Pulse',
        'In Action',
        'Failure Mode',
        'The Tinfoil Files',
        'Try This'
    ]
    
    # Split content into sections
    for i, section_name in enumerate(section_names):
        pattern = rf'^{re.escape(section_name)}:\s*$'
        match = re.search(pattern, content, re.MULTILINE)
        if match:
            start = match.end()
            # Find the end (next section or end of relevant content)
            end = len(content)
            for next_section in section_names[i+1:] + ['Follow-up heading', 'Follow-up tasks']:
                next_pattern = rf'^{re.escape(next_section)}:'
                next_match = re.search(next_pattern, content[start:], re.MULTILINE)
                if next_match:
                    end = start + next_match.start()
                    break
            
            section_content = content[start:end].strip()
            if section_name == 'The Tinfoil Files':
                (
                    data['tinfoil_kicker'],
                    data['tinfoil_intro'],
                    data['tinfoil_image'],
                    data['tinfoil_image_caption'],
                    data['tinfoil_lesson'],
                    section_content,
                ) = _split_tinfoil_section(section_content)
            items = parse_items(section_content, section_name)
            data['sections'][section_name] = items
    
    data['follow_up_tasks'] = parse_follow_up_tasks(content)
    heading_match = re.search(r'^Follow-up heading:\s*(.+)$', content, re.MULTILINE)
    _fh = heading_match.group(1).strip() if heading_match else ''
    data['follow_up_heading'] = _fh if _fh else 'How can AI help me?'

    return data


def parse_follow_up_tasks(content: str) -> list:
    """Parse bullet list after 'Follow-up tasks:'. Merges URL: or bare https lines into the previous item."""
    tasks = []
    followup_match = re.search(r'^Follow-up tasks:\s*$', content, re.MULTILINE)
    if not followup_match:
        return []
    rest = content[followup_match.end():].strip()
    current = None
    for raw_line in rest.split('\n'):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith('- '):
            if current is not None:
                tasks.append(current.strip())
            current = line[2:].strip()
        elif re.match(r'^URL:\s*', line, re.IGNORECASE):
            url = re.sub(r'^URL:\s*', '', line, count=1, flags=re.IGNORECASE).strip()
            if current is not None:
                current = f'{current} {url}'.strip()
            else:
                current = url
        elif re.match(r'^https?://', line):
            if current is not None:
                current = f'{current} {line}'.strip()
            else:
                current = line
        elif current is not None:
            current = f'{current} {line}'.strip()
        else:
            current = line
    if current is not None:
        tasks.append(current.strip())
    return tasks


def _split_tinfoil_section(section_content: str) -> tuple:
    """Pull Kicker, Intro, a section image, and a trailing TheLesson off The Tinfoil Files."""
    lines = section_content.splitlines()
    kicker = ''
    if lines and re.match(r'^Kicker:\s*', lines[0]):
        kicker = re.sub(r'^Kicker:\s*', '', lines[0]).strip()
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines = lines[1:]
    intro, rest = _split_tinfoil_intro('\n'.join(lines))
    image, caption, rest = _split_tinfoil_image(rest)
    lesson, rest = _split_tinfoil_lesson(rest)
    return kicker, intro, image, caption, lesson, rest


def _split_tinfoil_intro(section_content: str) -> tuple:
    """Pull a leading Intro: block off The Tinfoil Files. Blank lines stay paragraphs."""
    lines = section_content.splitlines()
    if not lines or not re.match(r'^Intro:\s*', lines[0]):
        return '', section_content
    paragraphs = []
    current = [re.sub(r'^Intro:\s*', '', lines[0]).strip()]
    rest_start = 1
    for i, line in enumerate(lines[1:], start=1):
        if re.match(r'^- Title:', line) or re.match(r'^Image:\s*', line):
            rest_start = i
            break
        if not line.strip():
            text = ' '.join(part for part in current if part).strip()
            if text:
                paragraphs.append(text)
            current = []
        else:
            current.append(line.strip())
        rest_start = i + 1
    else:
        rest_start = len(lines)
    text = ' '.join(part for part in current if part).strip()
    if text:
        paragraphs.append(text)
    rest = '\n'.join(lines[rest_start:]).strip()
    return '\n\n'.join(paragraphs), rest


def _split_tinfoil_image(section_content: str) -> tuple:
    """Pull a leading Image/Caption pair off The Tinfoil Files, before the items."""
    lines = section_content.splitlines()
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    image = ''
    caption = ''
    if index < len(lines) and re.match(r'^Image:\s*', lines[index]):
        image = re.sub(r'^Image:\s*', '', lines[index]).strip()
        index += 1
        if index < len(lines) and re.match(r'^Caption:\s*', lines[index]):
            caption = re.sub(r'^Caption:\s*', '', lines[index]).strip()
            index += 1
    return image, caption, '\n'.join(lines[index:]).strip()


def _split_tinfoil_lesson(section_content: str) -> tuple:
    """Pull an unindented trailing TheLesson: off the section. Item lessons stay put."""
    match = re.search(r'(?m)^TheLesson:\s*', section_content)
    if not match:
        return '', section_content
    lesson = ' '.join(
        line.strip() for line in section_content[match.end():].splitlines() if line.strip()
    )
    return lesson, section_content[:match.start()].rstrip()


def parse_items(section_content: str, section_name: str) -> list:
    """Parse items from a section's content."""
    items = []
    
    # All possible field names
    field_names = [
        'Summary', 'Tags', 'URL', 'Image', 'Caption', 'Instructions',
        'Teaser', 'LinkText', 'TheNews', 'MyTake', 'Analysis', 'TheLesson',
        'Content', 'Intro', 'ThePrompt', 'WhyItWorks',
        'ArticleImage', 'ArticleImageCaption', 'Embed', 'TheUneasyPart'
    ]
    field_pattern = '|'.join(field_names)
    
    # Split by item markers (- Title:)
    item_blocks = re.split(r'^- Title:', section_content, flags=re.MULTILINE)
    
    for block in item_blocks[1:]:  # Skip first empty split
        item = {'Title': '', 'URLs': [], 'LinkLabels': []}  # URLs and LinkLabels stay parallel
        pending_link_text = ''

        def _save_field(field_name: str, parts: list):
            nonlocal pending_link_text
            if field_name == 'URL':
                url_val = ' '.join(parts).strip()
                if url_val:
                    item['URLs'].append(url_val)
                    item['LinkLabels'].append(pending_link_text)
                pending_link_text = ''
            elif field_name == 'LinkText':
                val = _join_field_value(parts).strip()
                pending_link_text = val
                if not item.get('LinkText') and val:
                    item['LinkText'] = val
            else:
                item[field_name] = _join_field_value(parts).strip()

        # First line is the title
        lines = block.strip().split('\n')
        if lines:
            item['Title'] = lines[0].strip()

        # Parse other fields
        current_field = None
        current_value = []

        for line in lines[1:]:
            # Check for field markers
            field_match = re.match(rf'^\s*({field_pattern}):\s*(.*)$', line)
            if field_match:
                # Save previous field if exists
                if current_field:
                    _save_field(current_field, current_value)

                current_field = field_match.group(1)
                current_value = [field_match.group(2).strip()] if field_match.group(2).strip() else []
            elif current_field and line.strip():
                current_value.append(line.strip())
            elif current_field and not line.strip():
                if current_value and current_value[-1] != '\n\n':
                    current_value.append('\n\n')

        # Save last field
        if current_field:
            _save_field(current_field, current_value)

        # Only add items with a title
        if item['Title']:
            items.append(item)
    
    return items


def format_date_display(date_str: str) -> str:
    """Convert YYYY-MM-DD to 'Jan 29, 2026' format."""
    try:
        dt = datetime.strptime(date_str, '%Y-%m-%d')
        return dt.strftime('%b %d, %Y')
    except:
        return date_str


def format_text(text: str) -> str:
    """Convert markdown formatting to HTML (links, bold, italics)."""
    if not text:
        return text

    def _md_link(match: re.Match) -> str:
        label = match.group(1)
        url = html.escape(match.group(2), quote=True)
        return f'<a href="{url}" target="_blank" rel="noopener">{label}</a>'

    text = re.sub(r'\[([^\]]+)\]\((https?://[^)\s]+)\)', _md_link, text)
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'<em>\1</em>', text)
    return text


INLINE_IMAGE_RE = re.compile(r'!\[([^\]]*)\]\(([^)]+)\)')


def _inline_figure_html(src: str, caption: str, issue_date: str, wide: bool = False) -> str:
    """Block figure for a markdown image inside a long body field."""
    src = (src or '').strip()
    caption = (caption or '').strip()
    if src.startswith(('http://', 'https://', '//')):
        path = src
    else:
        path = f"../assets/article-images/{issue_date}/{src}"
    alt = caption.split('|', 1)[0].strip() if caption else 'Illustration'
    cap_html = ''
    if caption:
        if '|' in caption:
            main_cap, sub_cap = caption.split('|', 1)
            main_cap = main_cap.strip()
            sub_cap = sub_cap.strip()
            cap_html = (
                f'\n          <figcaption>{html.escape(main_cap)}</figcaption>'
                f'\n          <p class="figure-subcaption">{html.escape(sub_cap)}</p>'
            )
        else:
            cap_html = f'\n          <figcaption>{html.escape(caption)}</figcaption>'
    classes = ['inline-figure']
    if wide:
        classes.append('wide')
    if Path(src).name.lower() in {'dazzle.jpeg', 'dazzle.jpg', 'dazzle.png'}:
        classes.append('logo')
    figure_class = ' '.join(classes)
    return (
        f'<figure class="{figure_class}">\n'
        f'          {_zoomable_img_html(path, alt, caption)}{cap_html}\n'
        f'        </figure>'
    )


def _format_prose_html(text: str) -> list:
    """Turn a prose fragment into paragraphs, h4 subheads, and bullet lists.

    A line that starts with "- " or "* " becomes a list item. Wrapped
    continuation lines stay in that item. A blank line ends the list.
    """
    chunks = re.split(r'(?:<br><br>|\n\n)+', text)
    parts = []
    for chunk in chunks:
        parts.extend(_format_chunk_html(chunk))
    return parts


def _format_chunk_html(chunk: str) -> list:
    """Render one paragraph-sized chunk, including any bullet lines inside it."""
    parts = []
    prose = []
    items = []

    def flush_prose():
        text = ' '.join(part for part in prose if part).strip()
        prose.clear()
        if not text:
            return
        heading = re.match(r'^##\s+(.+)$', text)
        if heading:
            parts.append(f'<h4>{format_text(heading.group(1).strip())}</h4>')
            return
        speaker = re.match(r'^(Muse|Harmony)\b', re.sub(r'\*+', '', text))
        if speaker:
            kind = 'chat-mine' if speaker.group(1) == 'Muse' else 'chat-theirs'
            parts.append(f'<p class="chat-line {kind}">{format_text(text)}</p>')
        else:
            parts.append(f'<p>{format_text(text)}</p>')

    def flush_items():
        if not items:
            return
        lis = ''.join(f'<li>{format_text(item)}</li>' for item in items)
        parts.append(f'<ul>{lis}</ul>')
        items.clear()

    for line in chunk.split('\n'):
        line = line.strip()
        if not line:
            continue
        bullet = re.match(r'^[-*]\s+(.+)$', line)
        if bullet:
            flush_prose()
            items.append(bullet.group(1).strip())
        else:
            flush_items()
            prose.append(line)
    flush_prose()
    flush_items()
    return parts


def format_body_html(text: str, issue_date: str = '') -> str:
    """Turn a notes body field into paragraphs, h4 subheads, and optional figures.

    A markdown image on its own line becomes a centered block figure:
        ![Caption that points at the thing](filename.png)
    Files resolve from assets/article-images/{issue_date}/. Other sections
    are unchanged unless they also include this syntax.
    """
    if not text:
        return ''
    parts = []
    pieces = INLINE_IMAGE_RE.split(text)
    i = 0
    while i < len(pieces):
        if i % 3 == 0:
            parts.extend(_format_prose_html(pieces[i]))
            i += 1
        else:
            alt, src = pieces[i], pieces[i + 1]
            src = src.strip()
            src_name = Path(src).name.lower()
            wide = (
                src_name.endswith('baconsoda.webp')
                or 'guided-learning' in src_name
                or '-chart' in src_name
            )
            parts.append(_inline_figure_html(src, alt, issue_date, wide=wide))
            i += 2
    return '\n        '.join(parts)


def linkify_plain_urls(text: str) -> str:
    """Turn bare http(s) URLs into anchor tags for follow-up and similar plain-text lines.

    Only linkifies text outside HTML tags, so a URL already inside an
    href attribute (from a markdown link) is left alone.
    """
    if not text:
        return text
    parts = re.split(r'(<[^>]+>)', text)
    for i, part in enumerate(parts):
        if part.startswith('<'):
            continue
        parts[i] = re.sub(
            r'(https?://[^\s<>"\'\)]+)',
            r'<a href="\1" target="_blank" rel="noopener">\1</a>',
            part,
        )
    return ''.join(parts)


MAX_ISSUE_SOURCE_LINKS = 4


def _link_domain_label(url: str) -> str:
    if url.startswith('http') and '/' in url:
        host = url.split('/')[2]
    else:
        host = url
    return host.replace('www.', '')


def _story_links_html(
    urls: list,
    link_text: str = '',
    *,
    max_links: int = MAX_ISSUE_SOURCE_LINKS,
    default_label: str = 'Read More',
    extra_labels: dict | None = None,
    link_labels: list | None = None,
) -> str:
    """Render up to max_links source anchors on the issue page (stacked read-more rows)."""
    if not urls:
        return ''
    extra_labels = extra_labels or {}
    link_labels = link_labels or []
    shown = urls[:max_links]
    parts = []
    for i, url in enumerate(shown):
        per_label = link_labels[i].strip() if i < len(link_labels) and link_labels[i] else ''
        if per_label:
            label = per_label
        elif len(shown) == 1:
            label = link_text or default_label
        elif i == 0 and link_text:
            label = link_text
        else:
            host = _link_domain_label(url)
            label = extra_labels.get(host, host)
        safe_url = html.escape(url, quote=True)
        safe_label = html.escape(label)
        parts.append(
            f'<p class="read-more"><a href="{safe_url}" target="_blank" rel="noopener">'
            f'{safe_label} ↗</a></p>'
        )
    return '\n        ' + '\n        '.join(parts)


def _join_field_value(parts: list) -> str:
    """Join field value parts, preserving blank lines as <br><br> and bullet lines."""
    result = []
    buffer = []
    list_items = []

    def flush_prose():
        if buffer:
            result.append(' '.join(buffer))
            buffer.clear()

    def flush_list():
        if list_items:
            result.append('\n' + '\n'.join(list_items))
            list_items.clear()

    for part in parts:
        if part == '\n\n':
            flush_prose()
            flush_list()
            result.append('<br><br>')
        elif re.match(r'^[-*]\s+', part):
            flush_prose()
            list_items.append(part)
        elif list_items:
            list_items[-1] = f'{list_items[-1]} {part}'
        else:
            flush_list()
            buffer.append(part)
    flush_prose()
    flush_list()
    return ''.join(result)


def _zoomable_img_html(path: str, alt: str, caption: str = '') -> str:
    """Wrap an img in a button that opens the shared lightbox dialog."""
    alt_text = alt or 'Article image'
    alt_attr = html.escape(alt_text, quote=True)
    cap_attr = html.escape(caption or '', quote=True)
    src_attr = html.escape(path, quote=True)
    return (
        f'<button type="button" class="image-zoom" data-full="{src_attr}" '
        f'data-caption="{cap_attr}" aria-haspopup="dialog" '
        f'aria-label="Enlarge image: {alt_attr}">\n'
        f'            <img src="{src_attr}" alt="{alt_attr}">\n'
        f'          </button>'
    )


def _article_image_html(item: dict, issue_date: str) -> str:
    """Return HTML for optional article image (float left) or empty string."""
    img = (item.get('ArticleImage') or '').strip()
    if not img:
        return ''
    if img.startswith(('http://', 'https://', '//')):
        path = img
    else:
        path = f"../assets/article-images/{issue_date}/{img}"
    caption = (item.get('ArticleImageCaption') or '').strip()
    cap_html = f'\n          <figcaption>{html.escape(caption)}</figcaption>' if caption else ''
    alt = caption or 'Article image'
    return f'''        <figure class="article-image">
          {_zoomable_img_html(path, alt, caption)}{cap_html}
        </figure>
'''


def _demo_figure_html(image: str, caption: str, issue_date: str, alt: str = '') -> str:
    """Return HTML for a full-width demo GIF/image/video from assets/demos/{issue_date}/."""
    if not image:
        return ''
    media_path = f"../assets/demos/{issue_date}/{image}"
    caption_text = caption or alt
    ext = Path(image).suffix.lower()

    if ext in {'.mp4', '.webm', '.mov'}:
        mime = {
            '.mp4': 'video/mp4',
            '.webm': 'video/webm',
            '.mov': 'video/quicktime',
        }[ext]
        media_html = (
            f'<video controls playsinline preload="metadata" '
            f'title="{caption_text}">\n'
            f'            <source src="{media_path}" type="{mime}">\n'
            f'            Your browser does not support the video tag.\n'
            f'          </video>'
        )
    else:
        media_html = _zoomable_img_html(media_path, caption_text, caption)

    return f'''        <figure>
          {media_html}
          <figcaption>{html.escape(caption) if caption else ''}</figcaption>
        </figure>
'''


def _embed_html(url: str, caption: str, title: str = '') -> str:
    """Full-width iframe for a hosted demo."""
    url = (url or '').strip()
    if not url:
        return ''
    caption = (caption or '').strip()
    title_text = html.escape(title or caption or 'Live demo')
    cap_html = f'\n          <figcaption>{html.escape(caption)}</figcaption>' if caption else ''
    is_youtube = 'youtube.com/embed' in url or 'youtube-nocookie.com/embed' in url
    if is_youtube:
        allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share'
        referrer = 'strict-origin-when-cross-origin'
        fullscreen = ' allowfullscreen'
        loading = ''
    else:
        allow = 'fullscreen; xr-spatial-tracking'
        referrer = 'no-referrer-when-downgrade'
        fullscreen = ''
        loading = ' loading="lazy"'
    return (
        f'''        <figure class="demo-embed">
          <iframe src="{html.escape(url, quote=True)}" title="{title_text}"{loading} allow="{allow}" referrerpolicy="{referrer}"{fullscreen}></iframe>{cap_html}
        </figure>
'''
    )


def generate_quick_scan_html(item: dict, issue_date: str) -> str:
    """Generate HTML for Quick Scan items - brief teasers with links."""
    title = item.get('Title', '')
    teaser = item.get('Teaser', '') or item.get('Summary', '')
    link_text = item.get('LinkText', 'Read More')
    urls = item.get('URLs', [])
    article_img = _article_image_html(item, issue_date)

    link_html = _story_links_html(urls, link_text, link_labels=item.get('LinkLabels'))

    teaser_html = format_body_html(teaser, issue_date) if teaser else ''
    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {teaser_html}{link_html}
        </div>'''
    return f'''      <div class="quick-scan-item">
        <h3>{title}</h3>
{content_inner}
      </div>
'''


def generate_tool_drop_html(item: dict, issue_date: str) -> str:
    """Generate HTML for Tool Drop - The News + My Take format.

    Supports ArticleImage (float-left still from assets/article-images/),
    Image/Caption (GIF, image, or video from assets/demos/), and Embed
    (a live hosted demo iframe).
    """
    title = item.get('Title', '')
    the_news = item.get('TheNews', '') or item.get('Summary', '')
    my_take = item.get('MyTake', '')
    link_text = item.get('LinkText', '')
    urls = item.get('URLs', [])
    image = (item.get('Image') or '').strip()
    caption = (item.get('Caption') or '').strip()
    embed = (item.get('Embed') or '').strip()
    article_img = _article_image_html(item, issue_date)

    link_html = _story_links_html(urls, link_text, default_label='Learn More', link_labels=item.get('LinkLabels'))

    my_take_html = ''
    if my_take:
        my_take_html = f'\n        <p class="my-take"><strong>My Take:</strong> {format_text(my_take)}</p>'

    news_body = format_body_html(the_news, issue_date) if the_news else ''
    if news_body.startswith('<p>'):
        news_html = '<p><strong>The News:</strong> ' + news_body[len('<p>'):]
    elif news_body:
        news_html = f'<p><strong>The News:</strong></p>\n        {news_body}'
    else:
        news_html = ''

    demo_html = ''
    if image:
        demo_html = '\n' + _demo_figure_html(image, caption, issue_date, title)
    if embed:
        # Keep Image/Caption for a local demo; Embed can sit beside it.
        embed_caption = caption if not image else ''
        demo_html += '\n' + _embed_html(embed, embed_caption, title)

    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {news_html}{my_take_html}{demo_html}{link_html}
        </div>'''
    return f'''      <div class="content-card card-tool-drop">
        <h3><span class="icon">🛠️</span> {title}</h3>
{content_inner}
      </div>
'''


def generate_breakdown_html(item: dict, issue_date: str) -> str:
    """Generate HTML for The Breakdown - Analysis + The Lesson format."""
    title = item.get('Title', '')
    analysis = item.get('Analysis', '') or item.get('Summary', '')
    the_lesson = item.get('TheLesson', '')
    link_text = item.get('LinkText', 'Read More')
    urls = item.get('URLs', [])
    article_img = _article_image_html(item, issue_date)
    
    lesson_html = ''
    if the_lesson:
        lesson_html = f'\n        <div class="the-lesson"><strong>The Lesson:</strong> {format_text(the_lesson)}</div>'
    
    link_html = _story_links_html(urls, link_text, link_labels=item.get('LinkLabels'))

    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {format_body_html(analysis, issue_date)}{lesson_html}{link_html}
        </div>'''
    return f'''      <div class="content-card card-breakdown">
        <h3><span class="icon">🔬</span> {title}</h3>
{content_inner}
      </div>
'''


def generate_ed_pulse_html(item: dict, issue_date: str) -> str:
    """Generate HTML for Ed Pulse items."""
    title = item.get('Title', '')
    content = item.get('Content', '') or item.get('Summary', '')
    link_text = item.get('LinkText', '')
    urls = item.get('URLs', [])
    article_img = _article_image_html(item, issue_date)
    
    link_html = _story_links_html(urls, link_text, link_labels=item.get('LinkLabels'))

    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {format_body_html(content, issue_date)}{link_html}
        </div>'''
    return f'''      <div class="content-card card-ed-pulse">
        <h3><span class="icon">🎓</span> {title}</h3>
{content_inner}
      </div>
'''


def generate_field_notes_html(item: dict, issue_date: str) -> str:
    """Generate HTML for Field Notes — evergreen AI literacy explainers."""
    title = item.get('Title', '')
    content = item.get('Content', '') or item.get('Summary', '')
    link_text = item.get('LinkText', '')
    urls = item.get('URLs', [])
    article_img = _article_image_html(item, issue_date)

    link_html = _story_links_html(urls, link_text, link_labels=item.get('LinkLabels'))

    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {format_body_html(content, issue_date)}{link_html}
        </div>'''
    return f'''      <div class="content-card card-field-notes">
        <h3><span class="icon">📓</span> {title}</h3>
{content_inner}
      </div>
'''


def generate_card_html(item: dict, card_class: str, icon: str) -> str:
    """Generate HTML for a generic content card (fallback)."""
    title = item.get('Title', '')
    summary = item.get('Summary', '') or item.get('Content', '') or item.get('Teaser', '')
    urls = item.get('URLs', [])
    
    # If URLs exist, make title a link to the first one
    if urls:
        title_html = f'<a href="{urls[0]}" target="_blank" rel="noopener" style="color: inherit; text-decoration: none;">{title} ↗</a>'
    else:
        title_html = title
    
    links_html = _story_links_html(urls) if len(urls) > 1 else ''

    return f'''      <div class="content-card {card_class}">
        <h3><span class="icon">{icon}</span> {title_html}</h3>
        <p>{summary}</p>{links_html}
      </div>
'''


def generate_in_action_html(item: dict, issue_date: str) -> str:
    """Generate HTML for In Action items.

    Supports Image/Caption (GIF, image, or video from assets/demos/) as a
    full-width demo, or ArticleImage/ArticleImageCaption (float-left still
    from assets/article-images/).
    """
    title = item.get('Title', '')
    content = item.get('Content', '') or item.get('Summary', '')
    image = (item.get('Image') or '').strip()
    caption = (item.get('Caption') or '').strip()
    link_text = item.get('LinkText', '')
    urls = item.get('URLs', [])
    article_img = _article_image_html(item, issue_date)

    link_html = _story_links_html(urls, link_text, default_label='Learn More', link_labels=item.get('LinkLabels'))

    if image:
        demo_path = Path(__file__).parent.parent / 'assets' / 'demos' / issue_date / image
        if demo_path.is_file():
            html = f'''      <div class="content-card card-in-action">
        <h3><span class="icon">🎬</span> {title}</h3>
{format_body_html(content, issue_date)}
'''
            html += _demo_figure_html(image, caption, issue_date, title)
            html += link_html
            html += '      </div>\n'
            return html

    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {format_body_html(content, issue_date)}{link_html}
        </div>'''
    return f'''      <div class="content-card card-in-action">
        <h3><span class="icon">🎬</span> {title}</h3>
{content_inner}
      </div>
'''


def generate_failure_mode_html(item: dict, issue_date: str) -> str:
    """Generate HTML for Failure Mode items — a light-hearted 'AI fails' card.

    Supports Image/Caption (GIF or image from assets/demos/) like In Action, or
    ArticleImage/ArticleImageCaption (float-left image from assets/article-images/).
    """
    title = item.get('Title', '')
    content = item.get('Content', '') or item.get('Summary', '')
    image = (item.get('Image') or '').strip()
    caption = (item.get('Caption') or '').strip()
    link_text = item.get('LinkText', '')
    urls = item.get('URLs', [])
    embed = (item.get('Embed') or '').strip()
    article_img = _article_image_html(item, issue_date)

    link_html = _story_links_html(
        urls,
        link_text,
        extra_labels={
            'deflock.org': 'See cameras on DeFlock',
            'haveibeenflocked.com': 'Check a plate on Have I Been Flocked?',
        },
        link_labels=item.get('LinkLabels'),
    )

    embed_html = '\n' + _embed_html(embed, '' if image else caption, title) if embed else ''

    body = format_body_html(content, issue_date) if content else ''

    if image:
        card_html = f'''      <div class="content-card card-failure-mode">
        <h3><span class="icon">💥</span> {title}</h3>
        <div class="content-with-article-image">
{article_img}        {body}
        </div>
'''
        card_html += _demo_figure_html(image, caption, issue_date, title)
        card_html += embed_html
        card_html += link_html
        card_html += '      </div>\n'
        return card_html

    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {body}{embed_html}{link_html}
        </div>'''
    return f'''      <div class="content-card card-failure-mode">
        <h3><span class="icon">💥</span> {title}</h3>
{content_inner}
      </div>
'''


def generate_tinfoil_html(item: dict, issue_date: str) -> str:
    """A dark-file card. TheUneasyPart is the line that says why the item is in the file."""
    title = item.get('Title', '')
    content = item.get('Content', '') or item.get('Teaser', '') or item.get('Summary', '')
    uneasy = (item.get('TheUneasyPart') or '').strip()
    link_text = item.get('LinkText', '')
    urls = item.get('URLs', [])
    article_img = _article_image_html(item, issue_date)
    link_html = _story_links_html(
        urls,
        link_text,
        extra_labels={
            'dwarkesh.com': "Ajeya Cotra on Dwarkesh Patel",
            'openai.com': "OpenAI's statement",
            'pm.gov.au': "Read the Prime Minister's account",
        },
        link_labels=item.get('LinkLabels'),
    )
    uneasy_html = ''
    if uneasy:
        uneasy_html = (
            f'\n        <p class="tinfoil-uneasy"><strong>How can this go wrong:</strong> '
            f'{format_text(uneasy)}</p>'
        )
    body = format_body_html(content, issue_date) if content else ''
    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {body}{uneasy_html}{link_html}
        </div>'''
    return f'''      <div class="content-card card-tinfoil">
        <h3><span class="icon">🗂️</span> {title}</h3>
{content_inner}
      </div>
'''


def generate_try_this_html(item: dict, issue_date: str) -> str:
    """Generate HTML for Try This items with Intro, Prompt, and Why It Works."""
    title = item.get('Title', '')
    intro = item.get('Intro', '') or item.get('Instructions', '')
    the_prompt = item.get('ThePrompt', '')
    why_it_works = item.get('WhyItWorks', '')
    image = (item.get('Image') or '').strip()
    caption = (item.get('Caption') or '').strip()
    urls = item.get('URLs', [])
    article_img = _article_image_html(item, issue_date)
    
    if not title:
        return ''
    
    # Build the content
    intro_html = f'<p>{format_text(intro)}</p>' if intro else ''
    
    demo_html = ''
    if image:
        image_path = f"../assets/demos/{issue_date}/{image}"
        demo_html = f'''        <figure class="try-this-demo">
          {_zoomable_img_html(image_path, caption or title, caption)}
          <figcaption>{html.escape(caption) if caption else ''}</figcaption>
        </figure>
'''
    
    prompt_html = ''
    if the_prompt:
        prompt_display = the_prompt.strip()
        if len(prompt_display) >= 2 and prompt_display[0] == prompt_display[-1] and prompt_display[0] in '"\'':
            prompt_display = prompt_display[1:-1]
        prompt_html = f'''
        <div class="the-prompt">
          <p class="prompt-label">The Prompt:</p>
          <blockquote>"{format_text(prompt_display)}"</blockquote>
        </div>'''
    
    why_html = ''
    if why_it_works:
        why_html = f'\n        <p class="why-it-works"><strong>Why it works:</strong> {format_text(why_it_works)}</p>'
    
    url_html = _story_links_html(
        urls,
        item.get('LinkText', ''),
        default_label='Learn more',
        link_labels=item.get('LinkLabels'),
    )
    
    content_inner = f'''        <div class="content-with-article-image">
{article_img}        {intro_html}{demo_html}{prompt_html}{why_html}{url_html}
        </div>'''
    return f'''      <div class="try-this-box">
        <h3>{title}</h3>
{content_inner}
      </div>
'''


def generate_follow_up_html(tasks: list, heading: str = 'How can AI help me?') -> str:
    """Generate HTML for follow-up tasks block (after Try This). Heading comes from Follow-up heading: in markdown."""
    if not tasks:
        return ''
    items_html = ''
    for task in tasks:
        line_html = linkify_plain_urls(format_text(task))
        items_html += f'        <li>{line_html}</li>\n'
    title = html.escape(heading)
    return f'''      <div class="follow-up-block">
        <h3 class="follow-up-heading">{title}</h3>
        <ul class="follow-up-tasks">
{items_html}      </ul>
      </div>
'''


def generate_issue_html(data: dict) -> str:
    """Generate the complete issue HTML."""
    date_display = format_date_display(data['issue_date'])
    issue_num = data['issue_number']
    
    # Section icons mapping
    section_icons = {
        'Quick Scan': '⚡',
        'The Feed': '📰',
        'Tool Drop': '🛠️',
        'The Breakdown': '🔬',
        'Field Notes': '📓',
        'Ed Pulse': '🎓',
        'In Action': '🎬',
        'Failure Mode': '💥',
        'The Tinfoil Files': '🗂️',
        'Try This': '💡'
    }
    
    card_classes = {
        'Quick Scan': 'card-quick-scan',
        'The Feed': 'card-feed',
        'Tool Drop': 'card-tool-drop',
        'The Breakdown': 'card-breakdown',
        'Field Notes': 'card-field-notes',
        'Ed Pulse': 'card-ed-pulse',
        'In Action': 'card-in-action',
        'Failure Mode': 'card-failure-mode',
        'The Tinfoil Files': 'card-tinfoil'
    }
    
    header_images = {
        'Quick Scan': 'quick_scan_header.webp',
        'The Feed': 'the_feed_header.webp',
        'Tool Drop': 'tool_drop_header.webp',
        'The Breakdown': 'the_breakdown_header.webp',
        'Field Notes': 'field_notes_header.webp',
        'Ed Pulse': 'ed_pulse_header.webp',
        'In Action': 'in_action_header.webp',
        'Failure Mode': 'failure_mode_header.webp',
        'The Tinfoil Files': 'tinfoil_files_header.png',
        'Try This': 'try_this_header.webp'
    }
    
    section_ids = {
        'Quick Scan': 'quick-scan',
        'The Feed': 'the-feed',
        'Tool Drop': 'tool-drop',
        'The Breakdown': 'the-breakdown',
        'Field Notes': 'field-notes',
        'Ed Pulse': 'ed-pulse',
        'In Action': 'in-action',
        'Failure Mode': 'failure-mode',
        'The Tinfoil Files': 'tinfoil-files',
        'Try This': 'try-this'
    }

    # Resolve assets directory so we can fall back to a text divider when
    # a section header image hasn't been created yet.
    assets_images_dir = Path(__file__).parent.parent / 'assets' / 'images'
    
    # Build sections HTML
    sections_html = ''
    
    for section_name in ['Quick Scan', 'The Feed', 'Tool Drop', 'The Breakdown', 'Field Notes', 'Ed Pulse', 'In Action', 'Failure Mode', 'The Tinfoil Files', 'Try This']:
        items = data['sections'].get(section_name, [])
        is_tinfoil = section_name == 'The Tinfoil Files'
        if not items and not (is_tinfoil and data.get('tinfoil_intro')):
            continue
        
        section_id = section_ids[section_name]
        header_img = header_images[section_name]
        icon = section_icons.get(section_name, '📌')

        # Prefer the configured filename (.webp), but also accept .png / .jpg / .jpeg
        # so a header banner works even before it has been converted to webp.
        header_stem = Path(header_img).stem
        resolved_header = None
        for ext in (Path(header_img).suffix, '.webp', '.png', '.jpg', '.jpeg'):
            candidate = assets_images_dir / f'{header_stem}{ext}'
            if candidate.exists():
                resolved_header = candidate.name
                break

        header_id = '' if is_tinfoil else f' id="{section_id}"'
        if is_tinfoil:
            sections_html += f'      <div class="tinfoil-files" id="{section_id}">\n'

        if resolved_header:
            sections_html += f'''
      <!-- {section_name.upper()} -->
      <div class="section-header"{header_id}>
        <img src="../assets/images/{resolved_header}" alt="{section_name}">
      </div>
'''
        else:
            sections_html += f'''
      <!-- {section_name.upper()} -->
      <div class="section-divider"{header_id}>
        <h2><span class="icon">{icon}</span> {section_name}</h2>
        <div class="line"></div>
      </div>
'''
        if is_tinfoil and data.get('tinfoil_kicker'):
            sections_html += (
                f'      <h2 class="tinfoil-kicker">{html_escape(data["tinfoil_kicker"])}</h2>\n'
            )
        if is_tinfoil and data.get('tinfoil_intro'):
            for paragraph in data['tinfoil_intro'].split('\n\n'):
                if paragraph.strip():
                    sections_html += (
                        f'      <p class="tinfoil-intro">{html_escape(paragraph.strip())}</p>\n'
                    )
        if is_tinfoil and data.get('tinfoil_image'):
            sections_html += '      ' + _inline_figure_html(
                data['tinfoil_image'],
                data.get('tinfoil_image_caption') or '',
                data['issue_date'],
                wide=True,
            ) + '\n'
        
        for item in items:
            if section_name == 'Quick Scan':
                sections_html += generate_quick_scan_html(item, data['issue_date'])
            elif section_name == 'Tool Drop':
                sections_html += generate_tool_drop_html(item, data['issue_date'])
            elif section_name == 'The Breakdown':
                sections_html += generate_breakdown_html(item, data['issue_date'])
            elif section_name == 'Field Notes':
                sections_html += generate_field_notes_html(item, data['issue_date'])
            elif section_name == 'Ed Pulse':
                sections_html += generate_ed_pulse_html(item, data['issue_date'])
            elif section_name == 'In Action':
                sections_html += generate_in_action_html(item, data['issue_date'])
            elif section_name == 'Failure Mode':
                sections_html += generate_failure_mode_html(item, data['issue_date'])
            elif section_name == 'The Tinfoil Files':
                sections_html += generate_tinfoil_html(item, data['issue_date'])
            elif section_name == 'Try This':
                sections_html += generate_try_this_html(item, data['issue_date'])
            else:
                card_class = card_classes.get(section_name, '')
                sections_html += generate_card_html(item, card_class, icon)

        if is_tinfoil:
            if data.get('tinfoil_lesson'):
                sections_html += (
                    f'      <p class="tinfoil-lesson"><strong>The lesson:</strong> '
                    f'{html_escape(data["tinfoil_lesson"])}</p>\n'
                )
            sections_html += '      </div>\n'
        
        # After Try This items, add "How can AI help me?" block if we have follow-up tasks
        if section_name == 'Try This' and data.get('follow_up_tasks'):
            sections_html += generate_follow_up_html(
                data['follow_up_tasks'],
                data.get('follow_up_heading') or 'How can AI help me?',
            )
    
    # Build overview items (only for sections that have content)
    overview_items = ''
    for section_name in ['Quick Scan', 'The Feed', 'Tool Drop', 'The Breakdown', 'Field Notes', 'Ed Pulse', 'In Action', 'Failure Mode', 'The Tinfoil Files', 'Try This']:
        if data['sections'].get(section_name) or (section_name == 'The Tinfoil Files' and data.get('tinfoil_intro')):
            section_id = section_ids[section_name]
            icon = section_icons[section_name]
            overview_items += f'          <li><a href="#{section_id}">{icon} {section_name}</a></li>\n'
    
    html = f'''<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Artificial Insights — {date_display}</title>
    <style>
      :root {{
        --text: #0f172a;
        --muted: #64748b;
        --rule: #e2e8f0;
        --accent: #2563eb;
        --accent-hover: #1d4ed8;
        --accent-soft: #dbeafe;
        --card: #ffffff;
        --bg: #f8fafc;
        --shadow: 0 4px 20px rgba(15, 23, 42, 0.06);
        --shadow-hover: 0 8px 30px rgba(15, 23, 42, 0.12);
        --quick-scan: #8b5cf6;
        --feed: #0891b2;
        --tool-drop: #059669;
        --breakdown: #d97706;
        --field-notes: #4f46e5;
        --ed-pulse: #db2777;
        --in-action: #7c3aed;
        --failure-mode: #dc2626;
        --try-this: #0d9488;
        --tinfoil: #d6d3d1;
        --tinfoil-bg: #1c1917;
        --tinfoil-card: #292524;
      }}
      * {{ box-sizing: border-box; }}
      body {{
        font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
        color: var(--text);
        margin: 0;
        background: var(--bg);
        line-height: 1.6;
      }}
      
      /* Top Bar */
      .top-bar {{
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
        color: #fff;
        padding: 12px 20px;
        font-size: 13px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
      }}
      .top-bar a {{
        color: #94a3b8;
        text-decoration: none;
        transition: color 0.15s;
      }}
      .top-bar a:hover {{ color: #fff; }}
      .top-bar .date {{ color: #94a3b8; }}
      
      /* Container */
      .container {{
        max-width: 720px;
        margin: 0 auto;
        padding: 0 20px;
      }}
      
      /* Header */
      .header {{
        text-align: center;
        padding: 32px 0 24px;
      }}
      .header img {{
        max-width: 100%;
        border-radius: 16px;
        box-shadow: var(--shadow);
      }}
      
      /* Nav Links */
      .nav-links {{
        display: flex;
        justify-content: center;
        gap: 24px;
        padding: 16px 0;
        border-bottom: 2px solid var(--rule);
        margin-bottom: 24px;
        flex-wrap: wrap;
      }}
      .nav-links a {{
        color: var(--muted);
        text-decoration: none;
        font-size: 14px;
        font-weight: 600;
        padding: 6px 12px;
        border-radius: 6px;
        transition: all 0.15s;
      }}
      .nav-links a:hover {{ 
        color: var(--accent);
        background: var(--accent-soft);
      }}
      
      /* Issue Info */
      .issue-info {{
        text-align: center;
        margin-bottom: 32px;
      }}
      .issue-info h1 {{
        font-size: 36px;
        margin: 0 0 8px;
        letter-spacing: -0.5px;
        background: linear-gradient(135deg, var(--text) 0%, var(--muted) 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
      }}
      .issue-info .meta {{
        color: var(--muted);
        font-size: 15px;
        margin: 0;
      }}
      .issue-info .issue-date {{
        color: var(--muted);
        font-size: 15px;
        margin: 0 0 8px;
        font-weight: 600;
      }}
      .issue-info .meta .icon {{ margin-right: 6px; }}
      
      /* Issue Overview */
      .overview {{
        background: linear-gradient(135deg, #ffffff 0%, #f8fafc 100%);
        border: 1px solid var(--rule);
        border-radius: 16px;
        padding: 20px 24px;
        margin-bottom: 32px;
        box-shadow: var(--shadow);
      }}
      .overview h2 {{
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 1.5px;
        color: var(--muted);
        margin: 0 0 14px;
        display: flex;
        align-items: center;
        gap: 8px;
      }}
      .overview h2::before {{
        content: "📑";
        font-size: 14px;
      }}
      .overview ul {{
        margin: 0;
        padding: 0;
        list-style: none;
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
      }}
      .overview li {{
        padding: 0;
      }}
      .overview a {{
        color: var(--text);
        text-decoration: none;
        font-weight: 600;
        font-size: 13px;
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 8px 14px;
        border-radius: 8px;
        transition: all 0.2s;
      }}
      .overview a:hover {{ 
        transform: translateY(-2px);
        box-shadow: 0 4px 12px rgba(0,0,0,0.15);
      }}
      .overview a[href="#quick-scan"] {{ background: #f3e8ff; color: var(--quick-scan); }}
      .overview a[href="#the-feed"] {{ background: #cffafe; color: var(--feed); }}
      .overview a[href="#tool-drop"] {{ background: #d1fae5; color: var(--tool-drop); }}
      .overview a[href="#the-breakdown"] {{ background: #fef3c7; color: var(--breakdown); }}
      .overview a[href="#field-notes"] {{ background: #e0e7ff; color: var(--field-notes); }}
      .overview a[href="#ed-pulse"] {{ background: #fce7f3; color: var(--ed-pulse); }}
      .overview a[href="#in-action"] {{ background: #ede9fe; color: var(--in-action); }}
      .overview a[href="#failure-mode"] {{ background: #fee2e2; color: var(--failure-mode); }}
      .overview a[href="#tinfoil-files"] {{ background: #292524; color: #e7e5e4; }}
      .overview a[href="#try-this"] {{ background: #ccfbf1; color: var(--try-this); }}
      
      /* Section Header Image */
      .section-header {{
        margin: 48px 0 20px;
        border-radius: 12px;
        overflow: hidden;
      }}
      .section-header img {{
        width: 100%;
        height: auto;
        display: block;
      }}
      
      /* Section Divider (fallback for no image) */
      .section-divider {{
        display: flex;
        align-items: center;
        gap: 16px;
        margin: 48px 0 20px;
      }}
      .section-divider h2 {{
        margin: 0;
        font-size: 26px;
        white-space: nowrap;
        display: flex;
        align-items: center;
        gap: 10px;
      }}
      .section-divider .line {{
        flex: 1;
        height: 4px;
        border-radius: 2px;
        background: linear-gradient(90deg, var(--tool-drop) 0%, transparent 100%);
      }}
      
      /* Content Card */
      .content-card {{
        background: var(--card);
        border: 1px solid var(--rule);
        border-radius: 14px;
        padding: 22px 26px;
        margin-bottom: 16px;
        box-shadow: var(--shadow);
        border-left: 5px solid var(--accent);
        transition: all 0.2s ease;
        position: relative;
        overflow: hidden;
      }}
      .content-card:hover {{
        transform: translateY(-2px);
        box-shadow: var(--shadow-hover);
      }}
      .content-card::before {{
        content: "";
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 3px;
        background: linear-gradient(90deg, transparent, rgba(255,255,255,0.5), transparent);
        opacity: 0;
        transition: opacity 0.2s;
      }}
      .content-card:hover::before {{
        opacity: 1;
      }}
      .card-quick-scan {{ border-left-color: var(--quick-scan); }}
      .card-feed {{ border-left-color: var(--feed); }}
      .card-tool-drop {{ border-left-color: var(--tool-drop); }}
      .card-breakdown {{ border-left-color: var(--breakdown); }}
      .card-field-notes {{ border-left-color: var(--field-notes); }}
      .card-ed-pulse {{ border-left-color: var(--ed-pulse); }}
      .card-in-action {{ border-left-color: var(--in-action); }}
      .card-failure-mode {{ border-left-color: var(--failure-mode); }}
      .tinfoil-files {{
        background: var(--tinfoil-bg);
        color: #f5f5f4;
        margin: 48px 0 28px;
        padding: 8px 18px 22px;
        border-radius: 16px;
        border: 1px solid #a8a29e;
      }}
      .tinfoil-files .section-header {{
        margin: 12px 0 16px;
      }}
      .tinfoil-files .tinfoil-kicker {{
        margin: 2px 4px 12px;
        font-size: 22px;
        line-height: 1.3;
        color: #fafaf9;
      }}
      .tinfoil-files .tinfoil-intro {{
        margin: 0 4px 12px;
        color: #d6d3d1;
        font-size: 15px;
      }}
      .tinfoil-files .tinfoil-lesson {{
        margin: 6px 0 8px;
        padding: 14px 16px;
        background: #0c0a09;
        border: 1px solid #a8a29e;
        border-radius: 10px;
        color: #f5f5f4;
        font-size: 15px;
      }}
      .tinfoil-files .tinfoil-lesson strong {{
        color: #fafaf9;
      }}
      .tinfoil-files .content-card {{
        background: var(--tinfoil-card);
        color: #f5f5f4;
        border-color: #44403c;
        border-left-color: var(--tinfoil);
        box-shadow: none;
      }}
      .tinfoil-files .content-card h3,
      .tinfoil-files .content-card p,
      .tinfoil-files .content-card strong {{
        color: #f5f5f4;
      }}
      .tinfoil-files .content-card p {{
        color: #d6d3d1;
      }}
      .tinfoil-files .tinfoil-uneasy {{
        margin-top: 14px !important;
        padding: 12px 14px;
        background: #1c1917;
        border-radius: 8px;
        border: 1px solid #57534e;
        color: #e7e5e4 !important;
      }}
      .tinfoil-files .read-more a {{
        color: #e7e5e4;
      }}
      .tinfoil-files .article-image figcaption,
      .tinfoil-files .inline-figure figcaption {{
        color: #a8a29e;
      }}
      .content-card h3 {{
        margin: 0 0 10px;
        font-size: 18px;
        display: flex;
        align-items: center;
        gap: 8px;
      }}
      .content-card h3 .icon {{
        font-size: 20px;
      }}
      .content-card h3 a {{
        transition: opacity 0.15s;
      }}
      .content-card h3 a:hover {{
        opacity: 0.7;
      }}
      .content-card p {{
        margin: 0;
        color: var(--muted);
        font-size: 15px;
      }}
      .content-card p + p {{
        margin-top: 12px;
      }}
      .card-breakdown p + p {{
        margin-top: 1em;
      }}
      .content-card h4 {{
        margin: 20px 0 8px;
        font-size: 16px;
        color: var(--text);
      }}
      .content-card h4 + p {{
        margin-top: 0;
      }}
      .content-card p + h4 {{
        margin-top: 20px;
      }}
      .source-links {{
        font-size: 13px;
        margin-top: 12px;
        padding-top: 10px;
        border-top: 1px solid var(--rule);
      }}
      .source-links a {{
        color: var(--accent);
        text-decoration: none;
      }}
      .source-links a:hover {{
        text-decoration: underline;
      }}
      
      /* Quick Scan Items */
      .quick-scan-item {{
        background: var(--card);
        border: 1px solid var(--rule);
        border-radius: 14px;
        padding: 22px 26px;
        margin-bottom: 16px;
        box-shadow: var(--shadow);
        border-left: 5px solid var(--quick-scan);
        transition: all 0.2s ease;
      }}
      .quick-scan-item:hover {{
        transform: translateY(-2px);
        box-shadow: var(--shadow-hover);
      }}
      .quick-scan-item h3 {{
        margin: 0 0 10px;
        font-size: 18px;
        color: var(--text);
      }}
      .quick-scan-item p {{
        margin: 0;
        color: var(--muted);
        font-size: 15px;
      }}
      .quick-scan-item p + p {{
        margin-top: 12px;
      }}
      .quick-scan-item ul,
      .content-card ul {{
        margin: 12px 0 0;
        padding-left: 1.2em;
        color: var(--muted);
        font-size: 15px;
      }}
      .quick-scan-item li,
      .content-card li {{
        margin: 0 0 8px;
      }}
      .quick-scan-item li:last-child,
      .content-card li:last-child {{
        margin-bottom: 0;
      }}
      .quick-scan-item ul + p,
      .content-card ul + p {{
        margin-top: 12px;
      }}
      
      /* Read More Links */
      .read-more {{
        margin-top: 12px !important;
      }}
      .read-more + .read-more {{
        margin-top: 6px !important;
      }}
      .read-more a {{
        color: var(--accent);
        text-decoration: none;
        font-weight: 600;
        font-size: 14px;
      }}
      .read-more a:hover {{
        text-decoration: underline;
      }}
      .try-this-box .read-more a {{
        color: var(--try-this);
      }}
      
      /* My Take styling */
      .my-take {{
        margin-top: 16px !important;
        padding: 14px 18px;
        background: linear-gradient(135deg, #d1fae5 0%, #ecfdf5 100%);
        border-radius: 8px;
        color: var(--text) !important;
      }}
      .inline-figure .figure-subcaption {{
        margin: 0.35rem 0 0;
        text-align: center;
        font-size: 0.92em;
        color: var(--muted);
        line-height: 1.45;
      }}
      
      /* The Lesson styling */
      .the-lesson {{
        margin-top: 20px;
        padding: 14px 18px;
        background: linear-gradient(135deg, #fef3c7 0%, #fde68a 100%);
        border-radius: 8px;
        font-size: 15px;
        color: var(--text);
        clear: both;
      }}
      
      /* Try This Box */
      .try-this-box {{
        background: linear-gradient(135deg, #f0fdfa 0%, #ccfbf1 100%);
        border: 2px solid var(--try-this);
        border-radius: 14px;
        padding: 22px 26px;
        margin: 20px 0;
        position: relative;
        overflow: hidden;
      }}
      .try-this-box::before {{
        content: "💡";
        position: absolute;
        top: -10px;
        right: 20px;
        font-size: 48px;
        opacity: 0.15;
      }}
      .try-this-box h3 {{
        color: var(--try-this);
        margin: 0 0 12px;
        font-size: 17px;
        display: flex;
        align-items: center;
        gap: 8px;
      }}
      .try-this-box h3::before {{
        content: "→";
        font-weight: bold;
      }}
      .try-this-box p {{
        margin: 0;
        color: var(--text);
        font-size: 15px;
      }}
      .try-this-box code {{
        background: rgba(13, 148, 136, 0.15);
        padding: 3px 8px;
        border-radius: 4px;
        font-size: 14px;
        font-family: "Consolas", monospace;
      }}
      .try-this-demo {{
        clear: both;
        margin: 16px 0;
      }}
      .try-this-demo img {{
        display: block;
        max-width: 100%;
        border-radius: 10px;
        border: 1px solid var(--rule);
        box-shadow: var(--shadow);
      }}
      .try-this-demo figcaption {{
        color: var(--muted);
        font-size: 13px;
        margin-top: 10px;
        text-align: center;
        font-style: italic;
      }}
      
      /* The Prompt styling */
      .the-prompt {{
        margin: 16px 0;
        padding: 16px 20px;
        background: rgba(13, 148, 136, 0.08);
        border-radius: 10px;
        border-left: 4px solid var(--try-this);
      }}
      .the-prompt .prompt-label {{
        font-weight: 700;
        color: var(--try-this);
        font-size: 13px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        margin: 0 0 10px;
      }}
      .the-prompt blockquote {{
        margin: 0;
        font-style: italic;
        color: var(--text);
        font-size: 15px;
        line-height: 1.7;
      }}
      .why-it-works {{
        margin-top: 14px !important;
        font-size: 14px;
        color: var(--muted) !important;
      }}
      
      /* How can AI help me? (follow-up tasks, inside Try This) */
      .follow-up-block {{
        margin: 24px 0 20px;
        padding: 20px 24px;
        background: linear-gradient(135deg, #f5f3ff 0%, #ede9fe 100%);
        border: 2px solid #8b5cf6;
        border-radius: 14px;
        border-left-width: 6px;
      }}
      .follow-up-block .follow-up-heading {{
        margin: 0 0 12px;
        font-size: 17px;
        color: #6d28d9;
        display: flex;
        align-items: center;
        gap: 8px;
      }}
      .follow-up-block .follow-up-heading::before {{
        content: "🎯";
        font-size: 20px;
      }}
      .follow-up-block .follow-up-tasks {{
        margin: 0;
        padding-left: 22px;
        color: var(--text);
        font-size: 15px;
        line-height: 1.65;
      }}
      .follow-up-block .follow-up-tasks li {{
        margin-bottom: 8px;
      }}
      .follow-up-block .follow-up-tasks li:last-child {{
        margin-bottom: 0;
      }}
      
      /* Article image (float left, text wrap) — optional per item */
      .content-with-article-image {{
        overflow: auto;
      }}
      .content-with-article-image::after {{
        content: "";
        display: table;
        clear: both;
      }}
      .article-image {{
        float: left;
        margin: 0 1.25em 1em 0;
        max-width: 40%;
        width: auto;
      }}
      .article-image img {{
        display: block;
        width: 100%;
        height: auto;
        max-width: 100%;
        border-radius: 10px;
        border: 1px solid var(--rule);
        box-shadow: var(--shadow);
      }}
      .article-image figcaption {{
        color: var(--muted);
        font-size: 12px;
        margin-top: 6px;
        font-style: italic;
      }}
      @media (max-width: 600px) {{
        .article-image {{
          float: none;
          max-width: 100%;
          margin: 0 auto 1em;
          display: block;
        }}
      }}
      .inline-figure {{
        clear: both;
        float: none;
        display: block;
        margin: 1.35rem auto 1.5rem;
        max-width: min(100%, 520px);
        width: 100%;
      }}
      .inline-figure.wide {{
        max-width: 100%;
      }}
      .inline-figure img {{
        display: block;
        width: 100%;
        height: auto;
      }}
      .inline-figure figcaption {{
        text-align: center;
      }}
      .inline-figure.logo {{
        max-width: 320px;
      }}
      .chat-line {{
        padding: 10px 14px;
        border-radius: 10px;
        border: 1px solid var(--rule);
      }}
      .chat-mine {{
        background: var(--accent-soft);
        border-color: #93c5fd;
        box-shadow: inset 4px 0 0 var(--accent);
      }}
      .chat-theirs {{
        background: #f8fafc;
        box-shadow: inset 4px 0 0 #94a3b8;
      }}

      .image-zoom {{
        display: block;
        width: 100%;
        padding: 0;
        margin: 0;
        border: 0;
        background: none;
        cursor: zoom-in;
        line-height: 0;
      }}
      .image-zoom:focus-visible {{
        outline: 2px solid var(--accent);
        outline-offset: 3px;
        border-radius: 10px;
      }}
      .image-lightbox {{
        padding: 0;
        border: 0;
        background: transparent;
        max-width: min(96vw, 1100px);
        max-height: 96vh;
      }}
      .image-lightbox::backdrop {{
        background: rgba(15, 23, 42, 0.72);
      }}
      .image-lightbox-inner {{
        position: relative;
        background: #fff;
        border-radius: 12px;
        padding: 20px 20px 16px;
        box-shadow: 0 20px 50px rgba(15, 23, 42, 0.35);
      }}
      .image-lightbox img {{
        display: block;
        max-width: min(92vw, 1040px);
        max-height: 82vh;
        width: auto;
        height: auto;
        margin: 0 auto;
        border-radius: 8px;
      }}
      .image-lightbox-caption {{
        margin: 10px 0 0;
        color: var(--muted);
        font-size: 14px;
        font-style: italic;
        text-align: center;
      }}
      .image-lightbox-close {{
        position: absolute;
        top: 8px;
        right: 8px;
        width: 36px;
        height: 36px;
        border: 0;
        border-radius: 999px;
        background: rgba(15, 23, 42, 0.8);
        color: #fff;
        font-size: 24px;
        line-height: 1;
        cursor: pointer;
      }}
      .image-lightbox-close:hover,
      .image-lightbox-close:focus-visible {{
        background: #0f172a;
      }}
      
      /* Demo Figure (In Action) */
      figure {{
        margin: 16px 0;
      }}
      figure img,
      figure video {{
        max-width: 100%;
        border-radius: 10px;
        border: 1px solid var(--rule);
        box-shadow: var(--shadow);
      }}
      figure video {{
        display: block;
        width: auto;
        height: auto;
        max-width: min(100%, 320px);
        max-height: 520px;
        margin: 0 auto;
        background: #0f172a;
        object-fit: contain;
      }}
      figcaption {{
        color: var(--muted);
        font-size: 13px;
        margin-top: 10px;
        text-align: center;
        font-style: italic;
      }}
      .demo-embed iframe {{
        display: block;
        width: 100%;
        height: min(78vh, 820px);
        min-height: 560px;
        border: 1px solid var(--rule);
        border-radius: 10px;
        background: #f8fafc;
        box-shadow: var(--shadow);
      }}
      
      /* Share Section */
      .share-section {{
        text-align: center;
        padding: 36px 28px;
        margin: 48px 0;
        background: linear-gradient(135deg, #f8fafc 0%, #e2e8f0 100%);
        border: 1px solid var(--rule);
        border-radius: 16px;
      }}
      .share-section h3 {{
        margin: 0 0 8px;
        font-size: 20px;
        color: var(--text);
      }}
      .share-section p {{
        margin: 0 0 20px;
        color: var(--muted);
        font-size: 15px;
      }}
      .share-link {{
        display: inline-flex;
        align-items: center;
        gap: 8px;
        background: var(--accent);
        color: #fff;
        padding: 12px 24px;
        border-radius: 10px;
        text-decoration: none;
        font-weight: 600;
        font-size: 14px;
        transition: all 0.2s;
      }}
      .share-link:hover {{
        background: var(--accent-hover);
        transform: translateY(-2px);
        box-shadow: 0 4px 12px rgba(37, 99, 235, 0.3);
      }}
      .share-link::before {{
        content: "✉️";
      }}
      
      /* Footer */
      footer {{
        border-top: 2px solid var(--rule);
        padding: 36px 0;
        text-align: center;
        color: var(--muted);
        font-size: 13px;
      }}
      footer a {{
        color: var(--muted);
        text-decoration: none;
        transition: color 0.15s;
      }}
      footer a:hover {{ color: var(--accent); }}
      footer .footer-links {{
        margin-bottom: 16px;
        display: flex;
        justify-content: center;
        gap: 24px;
        flex-wrap: wrap;
      }}
      footer .brand {{
        font-weight: 700;
        color: var(--text);
        font-size: 14px;
      }}
      
      /* Responsive */
      @media (max-width: 600px) {{
        .top-bar {{
          justify-content: center;
          text-align: center;
        }}
        .nav-links {{
          gap: 12px;
        }}
        .issue-info h1 {{
          font-size: 28px;
        }}
        .section-divider h2 {{
          font-size: 22px;
        }}
        .content-card, .overview, .try-this-box {{
          padding: 18px 20px;
        }}
        .overview a {{
          padding: 6px 10px;
          font-size: 12px;
        }}
      }}
      
      @media print {{
        .top-bar, .nav-links, .share-section, .image-lightbox {{ display: none; }}
        body {{ background: #fff; }}
        .content-card, .overview {{ box-shadow: none; }}
      }}
    </style>
  </head>
  <body>
    <div class="top-bar">
      <span class="date">📅 {date_display} · Issue #{issue_num}</span>
      <a href="#">🔗 Read Online</a>
    </div>
    
    <div class="container">
      <div class="header">
        <img src="../assets/images/artificial_insights_banner.webp" alt="Artificial Insights">
      </div>
      
      <nav class="nav-links">
        <a href="../index.html">📚 All Issues</a>
        <a href="../sources/{data['issue_date']}.html">🔍 Sources</a>
        <a href="#share">📤 Share</a>
      </nav>
      
      <div class="issue-info">
        <h1>Artificial Insights</h1>
        <p class="issue-date">📅 {date_display} · Issue #{issue_num}</p>
        <p class="meta"><span class="icon">⏱️</span> Your bi-weekly AI briefing · 5 min read</p>
      </div>
      
      <div class="overview">
        <h2>In This Issue</h2>
        <ul>
{overview_items}        </ul>
      </div>
{sections_html}
      <!-- SHARE -->
      <div class="share-section" id="share">
        <h3>Found this useful?</h3>
        <p>Share Artificial Insights with a colleague who might benefit.</p>
        <a href="mailto:?subject=Check%20out%20Artificial%20Insights&body=I%20thought%20you%20might%20find%20this%20AI%20newsletter%20useful%3A%20https%3A%2F%2Fbpmstc.github.io%2FArtificial-Insights%2F" class="share-link">Share via Email</a>
      </div>
      
      <footer>
        <div class="footer-links">
          <a href="../index.html">📚 All Issues</a>
          <a href="../sources/{data['issue_date']}.html">🔍 Sources</a>
          <a href="mailto:">✉️ Contact</a>
        </div>
        <p><span class="brand">Artificial Insights</span> · Issue #{issue_num} · {date_display}</p>
      </footer>
    </div>
    <dialog class="image-lightbox" id="image-lightbox" aria-label="Enlarged image">
      <div class="image-lightbox-inner">
        <button type="button" class="image-lightbox-close" aria-label="Close image">&times;</button>
        <img alt="">
        <p class="image-lightbox-caption"></p>
      </div>
    </dialog>
    <script>
    (function () {{
      var dialog = document.getElementById('image-lightbox');
      if (!dialog || typeof dialog.showModal !== 'function') return;
      var img = dialog.querySelector('img');
      var cap = dialog.querySelector('.image-lightbox-caption');
      var closeBtn = dialog.querySelector('.image-lightbox-close');
      document.querySelectorAll('.image-zoom').forEach(function (btn) {{
        btn.addEventListener('click', function () {{
          var thumb = btn.querySelector('img');
          img.src = btn.getAttribute('data-full') || (thumb ? thumb.src : '');
          img.alt = thumb ? thumb.alt : '';
          var caption = btn.getAttribute('data-caption') || '';
          cap.textContent = caption;
          cap.hidden = !caption;
          dialog.showModal();
        }});
      }});
      function closeLightbox() {{
        dialog.close();
      }}
      closeBtn.addEventListener('click', closeLightbox);
      dialog.addEventListener('click', function (event) {{
        if (event.target === dialog) closeLightbox();
      }});
      dialog.addEventListener('close', function () {{
        img.removeAttribute('src');
      }});
    }})();
    </script>
  </body>
</html>
'''
    return html


def generate_sources_html(data: dict) -> str:
    """Generate the sources HTML page."""
    date_display = format_date_display(data['issue_date'])
    issue_num = data['issue_number']
    issue_url = f"../issues/{data['issue_date']}.html"
    
    section_icons = {
        'Quick Scan': '⚡',
        'The Feed': '📰',
        'Tool Drop': '🛠️',
        'The Breakdown': '🔬',
        'Field Notes': '📓',
        'Ed Pulse': '🎓',
        'In Action': '🎬',
        'Failure Mode': '💥',
        'The Tinfoil Files': '🗂️',
        'Try This': '💡'
    }
    
    # Collect all sources
    sources_html = ''
    for section_name in ['Quick Scan', 'The Feed', 'Tool Drop', 'The Breakdown', 'Field Notes', 'Ed Pulse', 'In Action', 'Failure Mode', 'The Tinfoil Files', 'Try This']:
        items = data['sections'].get(section_name, [])
        url_entries = []
        for item in items:
            item_urls = item.get('URLs', [])
            item_labels = item.get('LinkLabels', [])
            title = item.get('Title', '')
            has_distinct_labels = len(item_urls) > 1 and any(item_labels[1:])
            for idx, url in enumerate(item_urls):
                if url:
                    per_label = item_labels[idx].strip() if idx < len(item_labels) and item_labels[idx] else ''
                    label = f"{title} — {per_label}" if (has_distinct_labels and per_label) else title
                    url_entries.append((url, label))
        
        if url_entries:
            icon = section_icons.get(section_name, '📌')
            sources_html += f'      <h3>{icon} {section_name}</h3>\n      <ul>\n'
            for url, label in url_entries:
                sources_html += f'        <li><a href="{url}" target="_blank" rel="noopener">{label} ↗</a></li>\n'
            sources_html += '      </ul>\n'
    
    html = f'''<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Sources — Artificial Insights #{issue_num}</title>
    <style>
      :root {{
        --text: #0f172a;
        --muted: #64748b;
        --rule: #e2e8f0;
        --accent: #2563eb;
        --accent-hover: #1d4ed8;
        --accent-soft: #dbeafe;
        --card: #ffffff;
        --bg: #f8fafc;
        --shadow: 0 4px 20px rgba(15, 23, 42, 0.06);
      }}
      * {{ box-sizing: border-box; }}
      body {{
        font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
        color: var(--text);
        margin: 0;
        background: var(--bg);
        line-height: 1.7;
      }}
      .top-bar {{
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
        color: #fff;
        padding: 12px 20px;
        font-size: 13px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
      }}
      .top-bar a {{
        color: #94a3b8;
        text-decoration: none;
        transition: color 0.15s;
      }}
      .top-bar a:hover {{ color: #fff; }}
      .top-bar .date {{ color: #94a3b8; }}
      .container {{
        max-width: 720px;
        margin: 0 auto;
        padding: 0 20px 60px;
      }}
      .header {{
        text-align: center;
        padding: 32px 0 24px;
      }}
      .header img {{
        max-width: 100%;
        border-radius: 16px;
        box-shadow: var(--shadow);
      }}
      .nav-links {{
        display: flex;
        justify-content: center;
        gap: 24px;
        padding: 16px 0;
        border-bottom: 2px solid var(--rule);
        margin-bottom: 24px;
        flex-wrap: wrap;
      }}
      .nav-links a {{
        color: var(--muted);
        text-decoration: none;
        font-size: 14px;
        font-weight: 600;
        padding: 6px 12px;
        border-radius: 6px;
        transition: all 0.15s;
      }}
      .nav-links a:hover {{
        color: var(--accent);
        background: var(--accent-soft);
      }}
      h1 {{
        font-size: 32px;
        margin: 32px 0 8px;
        letter-spacing: -0.5px;
      }}
      .meta {{
        color: var(--muted);
        font-size: 15px;
        margin-bottom: 32px;
      }}
      h3 {{
        font-size: 18px;
        margin: 28px 0 12px;
        display: flex;
        align-items: center;
        gap: 8px;
      }}
      ul {{
        margin: 0 0 20px;
        padding-left: 24px;
      }}
      li {{
        margin-bottom: 8px;
      }}
      a {{
        color: var(--accent);
        text-decoration: none;
        transition: color 0.15s;
      }}
      a:hover {{
        color: var(--accent-hover);
        text-decoration: underline;
      }}
      footer {{
        border-top: 2px solid var(--rule);
        padding: 36px 0;
        text-align: center;
        color: var(--muted);
        font-size: 13px;
        margin-top: 48px;
      }}
      footer a {{
        color: var(--muted);
      }}
      footer a:hover {{ color: var(--accent); }}
      footer .footer-links {{
        margin-bottom: 16px;
        display: flex;
        justify-content: center;
        gap: 24px;
        flex-wrap: wrap;
      }}
      footer .brand {{
        font-weight: 700;
        color: var(--text);
        font-size: 14px;
      }}
      @media (max-width: 600px) {{
        h1 {{ font-size: 26px; }}
        h3 {{ font-size: 16px; }}
      }}
    </style>
  </head>
  <body>
    <div class="top-bar">
      <span class="date">📅 {date_display} · Issue #{issue_num}</span>
      <a href="{issue_url}">← Back to Issue</a>
    </div>
    
    <div class="container">
      <div class="header">
        <img src="../assets/images/artificial_insights_banner.webp" alt="Artificial Insights">
      </div>
      
      <nav class="nav-links">
        <a href="../index.html">📚 All Issues</a>
        <a href="{issue_url}">📰 This Issue</a>
      </nav>
      
      <h1>🔍 Sources</h1>
      <p class="meta">References and links from Issue #{issue_num}</p>
      
{sources_html}
      <footer>
        <div class="footer-links">
          <a href="../index.html">📚 All Issues</a>
          <a href="{issue_url}">📰 This Issue</a>
        </div>
        <p><span class="brand">Artificial Insights</span> · Issue #{issue_num} · {date_display}</p>
      </footer>
    </div>
  </body>
</html>
'''
    return html


def main():
    if len(sys.argv) < 2:
        print("Usage: python generate_newsletter.py <markdown_file>")
        sys.exit(1)
    
    md_path = Path(sys.argv[1])
    if not md_path.exists():
        print(f"Error: File not found: {md_path}")
        sys.exit(1)

    # Warn about browser-unfriendly .mov demos (does not block generation)
    try:
        from validate_demo_videos import find_mov_files, find_mov_references
        mov_files = find_mov_files()
        mov_refs = find_mov_references()
        if mov_files or mov_refs:
            print(
                "WARNING: .mov / QuickTime demo media detected. "
                "Browsers often cannot play these. Convert to .mp4 "
                "(see: python scripts/validate_demo_videos.py)."
            )
            for path in mov_files:
                print(f"  - file: {path}")
            for path, line_no, filename in mov_refs:
                print(f"  - notes: {path}:{line_no} Image: {filename}")
    except Exception:
        pass
    
    # Read and parse markdown
    content = md_path.read_text(encoding='utf-8')
    data = parse_markdown(content)
    
    if not data['issue_date']:
        print("Error: Could not find 'Issue Date:' in markdown file")
        sys.exit(1)
    
    # Determine output paths
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    
    issue_path = project_root / 'issues' / f"{data['issue_date']}.html"
    sources_path = project_root / 'sources' / f"{data['issue_date']}.html"
    
    # Generate and write files
    issue_html = generate_issue_html(data)
    sources_html = generate_sources_html(data)
    
    issue_path.write_text(issue_html, encoding='utf-8')
    sources_path.write_text(sources_html, encoding='utf-8')
    
    print(f"Generated: {issue_path}")
    print(f"Generated: {sources_path}")


if __name__ == '__main__':
    main()

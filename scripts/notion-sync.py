#!/usr/bin/env python3
"""
Sync Notion database to Hugo markdown files
Converts Notion blocks to Hugo-compatible markdown
"""

import os
import re
import requests
from datetime import datetime
from pathlib import Path
# Configuration from environment variables
NOTION_TOKEN = os.environ.get('NOTION_TOKEN')
DATABASE_ID = os.environ.get('NOTION_DATABASE_ID')
OUTPUT_DIR = '../content/posts'
# Global map to store Notion Page ID -> Hugo Slug for link resolution
PAGE_ID_TO_SLUG = {}
# Global set of slugs being synced in the current run
SYNCED_SLUGS = set()
# Notion API setup
NOTION_API = 'https://api.notion.com/v1'
HEADERS = {
    'Authorization': f'Bearer {NOTION_TOKEN}',
    'Notion-Version': '2022-06-28',
    'Content-Type': 'application/json'
}
def query_database():
    """Fetch all published posts from Notion"""
    url = f'{NOTION_API}/databases/{DATABASE_ID}/query'
    # Only fetch published posts
    data = {
        'filter': {
            'property': 'Status',
            'status': {
                'equals': 'Ready'
            }
        },
        'sorts': [
            {
                'property': 'Published Date',
                'direction': 'descending'
            }
        ]
    }
    response = requests.post(url, headers=HEADERS, json=data)
    response.raise_for_status()
    return response.json()['results']

def get_page_content(page_id):
    """Fetch all blocks from a Notion page"""
    url = f'{NOTION_API}/blocks/{page_id}/children'
    response = requests.get(url, headers=HEADERS)
    response.raise_for_status()
    return response.json()['results']

def notion_to_markdown(blocks, slug):
    """Convert Notion blocks to markdown"""
    markdown = []
    first_image_path = None
    image_counter = 1
    for block in blocks:
        block_type = block['type']
        # Paragraph
        if block_type == 'paragraph':
            text = rich_text_to_markdown(block['paragraph']['rich_text'])
            # Fix Hugo summary divider if Notion auto-corrected the dashes
            text = re.sub(r'<![-—]+more[-—]+>', '<!--more-->', text)
            if text.strip():
                markdown.append(text)
        # Headings
        elif block_type == 'heading_1':
            text = rich_text_to_markdown(block['heading_1']['rich_text'])
            markdown.append(f'# {text}')
        elif block_type == 'heading_2':
            text = rich_text_to_markdown(block['heading_2']['rich_text'])
            markdown.append(f'## {text}')
        elif block_type == 'heading_3':
            text = rich_text_to_markdown(block['heading_3']['rich_text'])
            if text.strip().lower() == 'keywords':
                markdown.append('<br>\n<!--Keywords-->\n<hr>\n\n### Keywords')
            elif text.strip().lower() == 'images':
                markdown.append('<br>\n<!--Images-->\n<hr>\n\n### Images')
            elif text.strip().lower() == 'references':
                markdown.append('<br>\n<!--References-->\n<hr>\n\n### References')
            else:
                markdown.append(f'### {text}')
        # Lists
        elif block_type == 'bulleted_list_item':
            text = rich_text_to_markdown(block['bulleted_list_item']['rich_text'])
            markdown.append(f'- {text}')
        elif block_type == 'numbered_list_item':
            text = rich_text_to_markdown(block['numbered_list_item']['rich_text'])
            markdown.append(f'1. {text}')
        # Code blocks
        elif block_type == 'code':
            code = rich_text_to_markdown(block['code']['rich_text'])
            markdown.append(f'```md\n{code}\n```')
        # Quotes
        elif block_type == 'quote':
            text = rich_text_to_markdown(block['quote']['rich_text'])
            markdown.append(f'> {text}')
        # Images
        elif block_type == 'image':
            url = block['image'].get('file', {}).get('url') or block['image'].get('external', {}).get('url')
            if url:
                try:
                    # Ensure static/images/slug directory exists
                    img_dir = Path('../static/images') / slug
                    img_dir.mkdir(parents=True, exist_ok=True)
                    
                    # Get extension from URL
                    parsed_url = requests.utils.urlparse(url)
                    ext = os.path.splitext(parsed_url.path)[1]
                    if not ext:
                        ext = '.jpg'
                    
                    local_filename = f"image_{image_counter}{ext}"
                    local_filepath = img_dir / local_filename
                    
                    # Download the image
                    img_data = requests.get(url).content
                    with open(local_filepath, 'wb') as handler:
                        handler.write(img_data)
                    
                    # Path for Hugo relative to static folder
                    hugo_image_path = f"images/{slug}/{local_filename}"
                    
                    if first_image_path is None:
                        first_image_path = hugo_image_path
                        image_counter += 1
                        continue # Skip adding the first image to the main post body
                        
                    caption = rich_text_to_markdown(block['image'].get('caption', []))
                    alt_text = caption if caption else 'Image'
                    
                    # Root-relative path; Hugo adds the site address (canonifyURLs)
                    markdown.append(f'<img src="/{hugo_image_path}" alt="{alt_text}">')
                    image_counter += 1
                except Exception as e:
                    print(f"Failed to download image: {e}")
                    markdown.append(f'<img src="{url}" alt="Image">')
        # Divider
        elif block_type == 'divider':
            markdown.append('---')
            
    # Join the blocks: list items with single newline, other blocks with double newline
    result = []
    in_gallery = False
    
    for i, block in enumerate(markdown):
        is_img = block.startswith('<img')
        next_is_img = (i < len(markdown) - 1) and markdown[i+1].startswith('<img')
        
        if is_img and next_is_img and not in_gallery:
            result.append('<div class="image-gallery">\n')
            in_gallery = True
            
        result.append(block)
        
        if is_img and not next_is_img and in_gallery:
            result.append('\n</div>')
            in_gallery = False
            
        if i < len(markdown) - 1:
            is_list = block.startswith('- ') or re.match(r'^\d+\. ', block)
            next_is_list = markdown[i+1].startswith('- ') or re.match(r'^\d+\. ', markdown[i+1])
            
            if in_gallery:
                result.append('\n')
            elif is_list and next_is_list:
                result.append('\n')
            else:
                result.append('\n\n')
                
    return ''.join(result), first_image_path

def format_uuid_with_dashes(uuid_str):
    """Formats a 32-character UUID string with standard dashes"""
    if '-' in uuid_str:
        return uuid_str
    if len(uuid_str) == 32:
        return f"{uuid_str[:8]}-{uuid_str[8:12]}-{uuid_str[12:16]}-{uuid_str[16:20]}-{uuid_str[20:]}"
    return uuid_str

def retrieve_notion_page_slug(page_id):
    """Retrieve the slug of a Notion page directly using the page ID via Notion API"""
    try:
        formatted_id = format_uuid_with_dashes(page_id)
        url = f'{NOTION_API}/pages/{formatted_id}'
        response = requests.get(url, headers=HEADERS)
        if response.status_code == 200:
            page_data = response.json()
            props = page_data.get('properties', {})
            slug_prop = props.get('Slug')
            slug = ''
            if slug_prop and slug_prop.get('rich_text'):
                slug = slug_prop['rich_text'][0]['plain_text']
            if not slug:
                # Fallback to Name/Title property
                title_prop = props.get('Name') or props.get('Title')
                title = ''
                if title_prop and title_prop.get('title'):
                    title = title_prop['title'][0]['plain_text']
                if title:
                    slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
            return slug
    except Exception as e:
        print(f"Warning: Error retrieving Notion page properties for page {page_id}: {e}")
    return None

def is_slug_available(slug):
    """Checks if a slug corresponds to a post that exists on disk or is being synced"""
    if slug in SYNCED_SLUGS:
        return True
    filepath = Path(OUTPUT_DIR) / f"{slug}.md"
    return filepath.exists()

def resolve_notion_id_to_slug(notion_id):
    """Resolves a Notion page ID to a Hugo slug, querying the API if needed"""
    global PAGE_ID_TO_SLUG
    if notion_id in PAGE_ID_TO_SLUG:
        return PAGE_ID_TO_SLUG[notion_id]
    
    # Try fetching it directly from Notion API
    slug = retrieve_notion_page_slug(notion_id)
    if slug:
        PAGE_ID_TO_SLUG[notion_id] = slug
        return slug
    return None

def extract_notion_id(url):
    """Extracts a 32-digit Notion Page ID from a relative or absolute URL"""
    if not url:
        return None
    # Match standard UUID with dashes or a 32-character hex string
    match = re.search(r'([a-f0-9]{8}-?[a-f0-9]{4}-?[a-f0-9]{4}-?[a-f0-9]{4}-?[a-f0-9]{12})', url.lower())
    if match:
        return match.group(1).replace('-', '')
    # Match any 32-character hex sequence
    match_hex = re.search(r'([a-f0-9]{32})', url.lower())
    if match_hex:
        return match_hex.group(1)
    return None

def rich_text_to_markdown(rich_text):
    """Convert Notion rich text to markdown formatting"""
    if not rich_text:
        return ''
    result = []
    for text_obj in rich_text:
        text = text_obj['plain_text']
        annotations = text_obj['annotations']
        # Markdown ignores markers next to spaces ("**bold **"), so keep the
        # surrounding whitespace outside them
        stripped = text.strip()
        if not stripped:
            result.append(text)
            continue
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        text = stripped
        # Apply markdown formatting
        if annotations['bold']:
            text = f'**{text}**'
        if annotations['italic']:
            text = f'*{text}*'
        if annotations['code']:
            text = f'`{text}`'
        if annotations['strikethrough']:
            text = f'~~{text}~~'
        # Handle links
        if text_obj.get('href'):
            href = text_obj['href']
            notion_id = extract_notion_id(href)
            if notion_id and re.match(r'https?://', stripped):
                # Notion sometimes links a pasted URL to itself: use the URL
                href = stripped
            elif notion_id:
                slug = resolve_notion_id_to_slug(notion_id)
                if slug:
                    href = f"/posts/{slug}/"
            text = f'[{text}]({href})'
        result.append(f'{lead}{text}{trail}')
    return ''.join(result)

def extract_properties(page):
    """Extract front matter properties from Notion page"""
    props = page['properties']
    # Title
    title_prop = props.get('Name') or props.get('Title')
    title = ''
    if title_prop and title_prop.get('title'):
        title = title_prop['title'][0]['plain_text']
    # Date
    date_prop = props.get('Published Date') or props.get('Date')
    date = datetime.now().isoformat()
    if date_prop and date_prop.get('date'):
        date = date_prop['date']['start']
    # Slug
    slug_prop = props.get('Slug')
    slug = ''
    if slug_prop and slug_prop.get('rich_text'):
        slug = slug_prop['rich_text'][0]['plain_text']
    if not slug:
        # Auto-generate from title
        slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')
    # Description
    desc_prop = props.get('Description')
    description = ''
    if desc_prop and desc_prop.get('rich_text'):
        description = desc_prop['rich_text'][0]['plain_text']
    # Tags
    tags_prop = props.get('Tags')
    tags = []
    if tags_prop and tags_prop.get('multi_select'):
        tags = [tag['name'] for tag in tags_prop['multi_select']]
    # Category
    cat_prop = props.get('Categories')
    categories = []
    if cat_prop and cat_prop.get('multi_select'):
        categories = [category['name'] for category in cat_prop['multi_select']]

    # Author
    author_prop = props.get('Created By')
    author = ''
    if author_prop and author_prop.get('people'):
        author = author_prop['people'][0]['name']
    if not author:
        author = ""

    # Series
    series_prop = props.get('Series')
    series = ''
    if series_prop:
        if series_prop.get('select'):
            series = series_prop['select']['name']
        elif series_prop.get('rich_text') and series_prop['rich_text']:
            series = series_prop['rich_text'][0]['plain_text']

    # Series Order (Part / Episode / Weight)
    series_order_prop = props.get('Series Order') or props.get('Part') or props.get('Episode')
    series_order = None
    if series_order_prop:
        if series_order_prop.get('number') is not None:
            series_order = series_order_prop['number']
        elif series_order_prop.get('rich_text') and series_order_prop['rich_text']:
            try:
                series_order = int(series_order_prop['rich_text'][0]['plain_text'])
            except ValueError:
                pass

    return {
        'title': title,
        'date': date,
        'slug': slug,
        'description': description,
        'tags': tags,
        'categories': categories,
        'author': author,
        'series': series,
        'series_order': series_order
    }

def create_hugo_post(page_id, properties, content, first_image_path):
    """Create Hugo markdown file with front matter"""
    slug = properties['slug']
    filename = f"{slug}.md"
    filepath = Path(OUTPUT_DIR) / filename
    # Build front matter
    tags_str = ', '.join([f'"{tag}"' for tag in properties['tags']])
    categories_str = ', '.join([f'"{category}"' for category in properties['categories']])
    image_front_matter = f"{first_image_path}" if first_image_path else ""
    
    series_fm = ""
    if properties.get('series'):
        series_fm += f"series: \"{properties['series']}\"\n"
    if properties.get('series_order') is not None:
        series_fm += f"series_order: {properties['series_order']}\n"

    front_matter = f"""---
title: "{properties['title']}"
date: {properties['date']}
slug: "{properties['slug']}"
image: "{image_front_matter}"
author: "{properties['author']}"
categories: [{categories_str}]
{series_fm}draft: false
---
"""
    # Write file
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(front_matter)
        f.write(content)
    print(f'✓ Created: {filename}')
    return filename
    
def sync():
    """Main sync function"""
    print('🔄 Syncing Notion to Hugo...\n')
    # Fetch published posts
    try:
        pages = query_database()
        print(f'Found {len(pages)} ready posts\n')
    except Exception as e:
        print(f'❌ Error querying database: {e}')
        return

    # Populate page ID to slug mapping
    global PAGE_ID_TO_SLUG, SYNCED_SLUGS
    PAGE_ID_TO_SLUG = {}
    SYNCED_SLUGS = set()
    for page in pages:
        try:
            properties = extract_properties(page)
            norm_id = page['id'].replace('-', '')
            PAGE_ID_TO_SLUG[norm_id] = properties['slug']
            SYNCED_SLUGS.add(properties['slug'])
        except Exception as e:
            print(f'Warning: Could not extract properties for page ID {page.get("id")}: {e}')

    synced = 0
    errors = 0
    for page in pages:
        try:
            # Extract properties
            properties = extract_properties(page)
            # Fetch content and download images
            blocks = get_page_content(page['id'])
            content, first_image_path = notion_to_markdown(blocks, properties['slug'])
            # Create Hugo post
            create_hugo_post(page['id'], properties, content, first_image_path)
            synced += 1
        except Exception as e:
            print(f'✗ Error processing page: {e}')
            errors += 1
    print(f'\n✅ Sync complete!')
    print(f'   Synced: {synced} posts')
    if errors > 0:
        print(f'   Errors: {errors} posts')
if __name__ == '__main__':
    # Validate environment variables
    if not NOTION_TOKEN:
        print('❌ Error: NOTION_TOKEN not set')
        exit(1)
    if not DATABASE_ID:
        print('❌ Error: NOTION_DATABASE_ID not set')
        exit(1)
    sync()
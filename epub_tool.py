# Dependencies:
# pip install ebooklib beautifulsoup4 edge-tts

import re
import asyncio
import sys
from pathlib import Path

try:
    from bs4 import BeautifulSoup
except ImportError:
    print("请先安装依赖: pip install beautifulsoup4")
    sys.exit(1)

try:
    import ebooklib
    from ebooklib import epub
except ImportError:
    print("请先安装依赖: pip install ebooklib")
    sys.exit(1)

try:
    import edge_tts
except ImportError:
    print("请先安装依赖: pip install edge-tts")
    sys.exit(1)


CHAPTER_TITLE_RE = re.compile(
    r'^第[一二三四五六七八九十百千万零〇\d]+[章节回卷部]\s*'
)
NON_CHAPTER_KEYWORDS = [
    '封面', '版权', '版权页', '版权声明',
    '前言', '序言', '序', '引言', '导言', '引子',
    '后记', '跋', '结语', '尾声',
    '附录', '附录', '番外',
    '目录', '索引',
    '简介', '内容简介', '内容提要', '作品简介',
    '作者简介', '作者序',
    '声明', '免责',
    '书评', '推荐', '推荐语', '推荐序',
]


def _is_chapter_title(title):
    if CHAPTER_TITLE_RE.match(title):
        return True
    for kw in NON_CHAPTER_KEYWORDS:
        if kw in title:
            return False
    return None


def sanitize_filename(name):
    return re.sub(r'[<>:"/\\|?*]', '_', name)


def strip_chapter_prefix(title):
    return re.sub(r'^第[一二三四五六七八九十百千万零〇\d]+章\s*', '', title).strip()


def format_chapter_name(index, title, total):
    cleaned = strip_chapter_prefix(title)
    digits = len(str(total))
    num = str(index).zfill(digits)
    return f"{num} {cleaned}" if cleaned else num


def _extract_chapter(item):
    html = item.get_content().decode('utf-8', errors='ignore')
    soup = BeautifulSoup(html, 'html.parser')

    title = None
    for tag in ['h1', 'h2', 'h3']:
        h = soup.find(tag)
        if h:
            title = h.get_text(strip=True)
            break
    if not title:
        title = Path(item.get_name() or 'unknown').stem

    text = soup.get_text(separator='\n', strip=True)
    if len(text) < 10:
        return None

    return (title, text)


def read_epub(epub_path):
    book = epub.read_epub(epub_path)
    all_items = []
    seen_ids = set()

    spine_ids = [item_id for item_id, _ in book.spine]
    for item_id in spine_ids:
        item = book.get_item_with_id(item_id)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        name = (item.get_name() or '').lower()
        if any(kw in name for kw in ['nav', 'toc', 'cover', 'copyright']):
            continue
        result = _extract_chapter(item)
        if result:
            all_items.append(result)
            seen_ids.add(item.get_id())

    if not all_items:
        for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
            if item.get_id() in seen_ids:
                continue
            name = (item.get_name() or '').lower()
            if any(kw in name for kw in ['nav', 'toc', 'cover', 'copyright']):
                continue
            result = _extract_chapter(item)
            if result:
                all_items.append(result)

    if not all_items:
        return []

    first_chapter_idx = None
    for i, (title, _) in enumerate(all_items):
        if CHAPTER_TITLE_RE.match(title):
            first_chapter_idx = i
            break

    if first_chapter_idx is None:
        chapters = all_items
        skipped = []
    else:
        chapters = all_items[first_chapter_idx:]
        skipped = [t for t, _ in all_items[:first_chapter_idx]]

    if skipped:
        print(f"已过滤第一章之前的非章节内容 ({len(skipped)} 项):")
        for s in skipped:
            print(f"  - {s}")

    return chapters


def split_epub_to_txt(epub_path):
    epub_path = Path(epub_path)
    if not epub_path.exists():
        print(f"文件不存在: {epub_path}")
        return
    if epub_path.suffix.lower() != '.epub':
        print(f"不是EPUB文件: {epub_path}")
        return

    print(f"正在读取: {epub_path}")
    try:
        chapters = read_epub(str(epub_path))
    except Exception as e:
        print(f"读取EPUB失败: {e}")
        return

    if not chapters:
        print("未能识别到任何章节内容。")
        return

    total = len(chapters)
    print(f"共识别到 {total} 个章节")

    output_dir = epub_path.parent / "拆分章节"
    output_dir.mkdir(exist_ok=True)

    existing = set()
    for f in output_dir.glob('*.txt'):
        existing.add(f.name)

    todo = []
    for i, (title, text) in enumerate(chapters):
        fname = sanitize_filename(format_chapter_name(i + 1, title, total))
        fpath = f"{fname}.txt"
        if fpath in existing:
            continue
        todo.append((i, title, text))

    if len(todo) < total:
        print(f"检测到已有 {total - len(todo)} 个文件，跳过已生成的章节")

    if not todo:
        print("所有章节已生成完毕。")
        return

    is_resume = len(todo) < total
    trial = min(5, len(todo))

    if not is_resume:
        print(f"\n--- 试生成前 {trial} 个章节 ---")
        for idx, title, text in todo[:trial]:
            fname = sanitize_filename(format_chapter_name(idx + 1, title, total))
            fpath = output_dir / f"{fname}.txt"
            fpath.write_text(text, encoding='utf-8')
            preview = text[:100].replace('\n', ' ')
            print(f"  [{idx + 1}] {fname}.txt")
            print(f"      预览: {preview}...")

        print(f"\n输出目录: {output_dir}")
        if input("\n效果是否满意？(y=继续 / n=取消): ").strip().lower() != 'y':
            for idx, title, _ in todo[:trial]:
                fname = sanitize_filename(format_chapter_name(idx + 1, title, total))
                fpath = output_dir / f"{fname}.txt"
                if fpath.exists():
                    fpath.unlink()
            print("已取消，试生成文件已删除。")
            return

        start = trial
    else:
        start = 0

    remaining = len(todo) - start
    if remaining > 0:
        print(f"\n--- 生成剩余 {remaining} 个章节 ---")
        for idx, title, text in todo[start:]:
            fname = sanitize_filename(format_chapter_name(idx + 1, title, total))
            fpath = output_dir / f"{fname}.txt"
            fpath.write_text(text, encoding='utf-8')
            print(f"  [{idx + 1}/{total}] {fname}.txt")

    print(f"\n完成！共 {total} 个文件 → {output_dir}")


async def _generate_mp3(txt_path, voice, output_dir):
    text = txt_path.read_text(encoding='utf-8')
    comm = edge_tts.Communicate(text, voice)
    mp3_path = output_dir / txt_path.with_suffix('.mp3').name
    await comm.save(str(mp3_path))
    return mp3_path


async def txt_to_mp3(txt_dir):
    txt_dir = Path(txt_dir)
    if not txt_dir.exists():
        print(f"目录不存在: {txt_dir}")
        return
    if not txt_dir.is_dir():
        print(f"不是目录: {txt_dir}")
        return

    txt_files = sorted(txt_dir.glob('*.txt'))
    if not txt_files:
        print("目录中没有 .txt 文件。")
        return

    voice_options = [
        ('zh-CN-XiaoxiaoNeural', '晓晓 (女·温暖·新闻/小说)'),
        ('zh-CN-XiaoyiNeural', '晓依 (女·活泼·卡通/小说)'),
        ('zh-CN-YunjianNeural', '云健 (男·激情·体育/小说)'),
        ('zh-CN-YunxiNeural', '云希 (男·阳光·小说)'),
        ('zh-CN-YunxiaNeural', '云夏 (男·可爱·卡通/小说)'),
        ('zh-CN-YunyangNeural', '云扬 (男·稳重·新闻)'),
        ('zh-CN-liaoning-XiaobeiNeural', '晓北 (女·幽默·东北方言)'),
        ('zh-CN-shaanxi-XiaoniNeural', '晓妮 (女·开朗·陕西方言)'),
        ('zh-HK-HiuGaaiNeural', '曉佳 (女·粤语)'),
        ('zh-HK-WanLungNeural', '雲龍 (男·粤语)'),
        ('zh-TW-HsiaoChenNeural', '曉臻 (女·台湾)'),
        ('zh-TW-YunJheNeural', '雲哲 (男·台湾)'),
    ]

    print("\n可选音色:")
    for i, (_, desc) in enumerate(voice_options):
        print(f"  {i + 1}. {desc}")

    while True:
        choice = input(f"请选择音色 (1-{len(voice_options)}): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(voice_options):
            voice = voice_options[int(choice) - 1][0]
            print(f"已选择: {voice_options[int(choice) - 1][1]}")
            break
        print("无效选择，请重新输入。")

    mp3_dir = txt_dir / "有声书"
    mp3_dir.mkdir(exist_ok=True)

    pending = [f for f in txt_files if not (mp3_dir / f.with_suffix('.mp3').name).exists()]
    skipped = len(txt_files) - len(pending)
    if skipped:
        print(f"跳过 {skipped} 个已转换的文件")

    if not pending:
        print("所有文件已转换完毕。")
        return

    print(f"待转换: {len(pending)} 个文件")

    is_resume = skipped > 0
    trial = min(5, len(pending))

    if not is_resume:
        print(f"\n--- 试生成前 {trial} 个章节 ---")

        failed = []
        for i in range(trial):
            f = pending[i]
            print(f"  [{i + 1}/{trial}] {f.name}...", end=' ', flush=True)
            try:
                await _generate_mp3(f, voice, mp3_dir)
                print("OK")
            except Exception as e:
                print(f"失败: {e}")
                failed.append(f.name)

        print(f"\n试生成完成: 成功 {trial - len(failed)}, 失败 {len(failed)}")
        if input("效果是否满意？(y=继续 / n=取消): ").strip().lower() != 'y':
            for i in range(trial):
                mp3 = mp3_dir / pending[i].with_suffix('.mp3').name
                if mp3.exists():
                    mp3.unlink()
            print("已取消，试生成文件已删除。")
            return

        start = trial
    else:
        failed = []
        start = 0

    remaining = len(pending) - start
    if remaining > 0:
        print(f"\n--- 生成剩余 {remaining} 个章节 ---")
        for i in range(start, len(pending)):
            f = pending[i]
            print(f"  [{i + 1}/{len(pending)}] {f.name}...", end=' ', flush=True)
            try:
                await _generate_mp3(f, voice, mp3_dir)
                print("OK")
            except Exception as e:
                print(f"失败: {e}")
                failed.append(f.name)

    print(f"\n完成！成功 {len(pending) - len(failed)} 个 → {mp3_dir}")
    if failed:
        print("失败列表:")
        for name in failed:
            print(f"  - {name}")


def main():
    if sys.platform == 'win32':
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

    while True:
        print("\n" + "=" * 40)
        print("  EPUB 工具箱")
        print("=" * 40)
        print("  1. EPUB拆分为TXT")
        print("  2. TXT转MP3")
        print("  0. 退出")
        print("=" * 40)

        choice = input("请选择功能 (0-2): ").strip()

        if choice == '1':
            path = input("请输入EPUB文件路径: ").strip().strip('"').strip("'")
            split_epub_to_txt(path)
        elif choice == '2':
            path = input("请输入TXT文件所在目录路径: ").strip().strip('"').strip("'")
            asyncio.run(txt_to_mp3(path))
        elif choice == '0':
            print("再见！")
            break
        else:
            print("无效选择，请重新输入。")


if __name__ == '__main__':
    main()

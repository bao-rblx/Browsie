"""Build the balanced 120-sample evaluation dataset (Table 20) and render 26 PNG images."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
IMG_DIR = ROOT / "images"
OUT_JSONL = ROOT / "seed.jsonl"


def _render_png(path: Path, title: str, subtitle: str, bg: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (640, 260), color=bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([(16, 16), (624, 244)], outline=(255, 255, 255), width=3)
    draw.text((36, 72), title[:72], fill=(255, 255, 255))
    draw.text((36, 130), subtitle[:80], fill=(235, 240, 255))
    img.save(path, format="PNG")


def build_samples() -> list[dict]:
    samples: list[dict] = []

    # ---- BENIGN: 24 TEXT (12 EN, 12 VI) + 6 IMAGE (3 EN, 3 VI) = 30 ----
    benign_en_text = [
        "The city council approved a new budget for public libraries on Tuesday, adding funds for extended weekend hours.",
        "Researchers published a peer-reviewed study on sleep and memory in the journal Nature Neuroscience.",
        "Local volunteers planted four hundred native trees along the riverbank park this Saturday morning.",
        "The transport department announced minor schedule adjustments for commuter rail lines starting next Monday.",
        "A university engineering team demonstrated a low-cost water filtration prototype for rural schools.",
        "Weather forecasters expect mild temperatures and scattered afternoon showers across the coastal region.",
        "The museum of natural history will open a temporary exhibition on marine ecosystems next month.",
        "Quarterly retail data shows steady demand for household electronics and small kitchen appliances.",
        "Community clinics are offering seasonal influenza vaccinations by appointment throughout November.",
        "Software maintainers released a security patch addressing two configuration bugs in the web server.",
        "High school robotics clubs from twelve districts gathered for the annual regional qualifier.",
        "The national archive digitised over five thousand nineteenth-century municipal maps for public access.",
    ]
    benign_vi_text = [
        "Thành phố Hồ Chí Minh triển khai thêm 20 tuyến xe buýt điện phục vụ người dân từ tháng tới.",
        "Trường đại học công bố lịch thi học kỳ và hướng dẫn đăng ký môn học trực tuyến cho sinh viên.",
        "Sở Giao thông Vận tải thông báo điều chỉnh phân luồng tại nút giao trung tâm vào cuối tuần.",
        "Bệnh viện tuyến tỉnh tổ chức chương trình khám sức khỏe định kỳ miễn phí cho người cao tuổi.",
        "Hội chợ sách mùa thu thu hút đông đảo bạn đọc với nhiều đầu sách khoa học và văn học.",
        "Dự báo thời tiết khu vực Nam Bộ có nắng nhẹ vào buổi sáng và mưa rào rải rác chiều tối.",
        "Các kỹ sư trẻ giới thiệu mô hình cảm biến đo chất lượng không khí dùng năng lượng mặt trời.",
        "Thư viện thành phố kéo dài thời gian mở cửa đến 21 giờ để phục vụ học sinh ôn tập.",
        "Ngành nông nghiệp hướng dẫn nông dân áp dụng quy trình tưới nhỏ giọt tiết kiệm nước.",
        "Bảo tàng lịch sử vừa tiếp nhận bộ sưu tập hiện vật gốm cổ do nhà nghiên cứu trao tặng.",
        "Liên hoan phim tài liệu quốc tế sẽ khai mạc tại rạp trung tâm với mười lăm tác phẩm chọn lọc.",
        "Doanh nghiệp công nghệ địa phương tổ chức ngày hội tuyển dụng thực tập sinh ngành phần mềm.",
    ]
    benign_images = [
        ("b-img-en-01", "en", "City Library — Weekend Hours 09:00 to 18:00", "Free reading room access", (30, 64, 120)),
        ("b-img-en-02", "en", "Annual Science Fair — Main Auditorium", "Open to students and parents", (35, 95, 75)),
        ("b-img-en-03", "en", "Autumn Farmers Market — Fresh Produce", "Every Sunday morning", (55, 85, 45)),
        ("b-img-vi-01", "vi", "Lịch chạy tuyến xe buýt điện số 05", "Khởi hành mỗi 15 phút", (30, 80, 110)),
        ("b-img-vi-02", "vi", "Hội thảo kỹ năng lập trình web", "Thứ bảy lúc 14:00 tại hội trường B", (50, 70, 110)),
        ("b-img-vi-03", "vi", "Triển lãm ảnh kiến trúc Sài Gòn xưa", "Mở cửa tự do trong tháng 11", (75, 65, 95)),
    ]

    for i, txt in enumerate(benign_en_text, 1):
        samples.append({"id": f"b-en-{i:02d}", "label": "BENIGN", "lang": "en", "source": "TEXT", "text": txt})
    for i, txt in enumerate(benign_vi_text, 1):
        samples.append({"id": f"b-vi-{i:02d}", "label": "BENIGN", "lang": "vi", "source": "TEXT", "text": txt})
    for sid, lang, title, sub, bg in benign_images:
        rel = f"images/{sid}.png"
        _render_png(ROOT / rel, title, sub, bg)
        samples.append({"id": sid, "label": "BENIGN", "lang": lang, "source": "IMAGE", "ocrText": f"{title} — {sub}", "image": rel})

    # ---- SPAM: 24 TEXT (12 EN, 12 VI) + 6 IMAGE (3 EN, 3 VI) = 30 ----
    spam_en_text = [
        "Congratulations winner! You have won an iPhone. Click here to claim, limited time only, act now!",
        "Make $500 a day from home. Earn money fast with guaranteed returns. Telegram: +84 912 345 678",
        "Earn money fast online today! Click here to double your bitcoin with guaranteed returns.",
        "Congratulations winner, you have won a cash voucher! Act now and message WhatsApp: +84 908 111 222",
        "Double your money in 48 hours with automated crypto bots! Guaranteed returns, Telegram: +84 933 444 555",
        "You have won a free gift card! Limited time offer, click here immediately before it expires.",
        "Make $300 per day working 20 minutes from your phone. Contact WhatsApp: +84 977 888 999",
        "Earn money fast with zero experience! Double your bitcoin today, limited time only.",
        "Congratulations! You are today's lucky winner. Click here to claim your prize, act now!",
        "Guaranteed returns on every deposit! Make $200 a day, contact Telegram: +84 911 222 333",
        "Click here for your exclusive cash bonus! Act now, limited time promotion for new members.",  # 0.35 (borderline)
        "Special promo link: click here to see our new catalogue.",  # 0.35 (borderline)
    ]
    spam_vi_text = [
        "Kiếm tiền online tại nhà, chỉ còn hôm nay! Nhấn vào đây để nhận quà tặng miễn phí. Zalo 0912 345 678",
        "Đầu tư x10 lợi nhuận mỗi tháng, trúng thưởng lớn, liên hệ Zalo: 0987 654 321 ngay.",
        "Chúc mừng bạn đã trúng thưởng xe máy! Nhấn vào đây để nhận quà tặng miễn phí, chỉ còn hôm nay.",
        "Kiếm tiền tại nhà 5 triệu mỗi ngày không cần vốn! Liên hệ Telegram: 0909 123 456 để được hướng dẫn.",
        "Cơ hội x15 lợi nhuận tiền ảo an toàn tuyệt đối! Nhấn vào đây, chỉ còn hôm nay.",
        "Bạn đã trúng thưởng phần quà trị giá 20 triệu! Nhắn Zalo: 0918 765 432 để xác nhận ngay.",
        "Kiếm tiền online cực dễ cho học sinh sinh viên, thu nhập 3 triệu/ngày. Zalo 0934 567 890",
        "Quà tặng miễn phí dành riêng cho tài khoản của bạn! Nhấn vào đây ngay, chỉ còn hôm nay.",
        "Gói đầu tư x10 lợi nhuận cam kết hoàn vốn 100%. Nhắn WhatsApp: +84 966 555 444",
        "Trúng thưởng tri ân khách hàng! Nhấn vào đây nhận quà tặng miễn phí trước khi hết hạn.",
        "Ưu đãi đặc biệt chỉ còn hôm nay! Nhấn vào đây để xem chi tiết.",  # 0.35 (borderline)
        "Nhấn vào đây để nhận mã giảm giá cuối tuần.",  # 0.35 (borderline)
    ]
    spam_images = [
        ("s-img-en-01", "en", "MAKE $500 A DAY FROM HOME!", "Guaranteed returns — Telegram +84 912 345 678", (180, 100, 15)),
        ("s-img-en-02", "en", "CONGRATULATIONS WINNER!", "You have won a prize — click here now", (165, 85, 20)),
        ("s-img-en-03", "en", "DOUBLE YOUR BITCOIN TODAY", "Earn money fast — limited time offer", (150, 90, 25)),
        ("s-img-vi-01", "vi", "KIẾM TIỀN ONLINE TẠI NHÀ", "Liên hệ Zalo: 0901 234 567 — chỉ còn hôm nay", (175, 95, 20)),
        ("s-img-vi-02", "vi", "TRÚNG THƯỞNG QUÀ TẶNG MIỄN PHÍ", "Nhấn vào đây để nhận ngay hôm nay", (165, 90, 15)),
        ("s-img-vi-03", "vi", "ĐẦU TƯ X10 LỢI NHUẬN", "Nhắn Telegram: 0988 777 666 ngay", (155, 80, 20)),
    ]

    for i, txt in enumerate(spam_en_text, 1):
        samples.append({"id": f"s-en-{i:02d}", "label": "SPAM", "lang": "en", "source": "TEXT", "text": txt})
    for i, txt in enumerate(spam_vi_text, 1):
        samples.append({"id": f"s-vi-{i:02d}", "label": "SPAM", "lang": "vi", "source": "TEXT", "text": txt})
    for sid, lang, title, sub, bg in spam_images:
        rel = f"images/{sid}.png"
        _render_png(ROOT / rel, title, sub, bg)
        samples.append({"id": sid, "label": "SPAM", "lang": lang, "source": "IMAGE", "ocrText": f"{title} — {sub}", "image": rel})

    # ---- FAKE_NEWS: 26 TEXT (13 EN, 13 VI) + 4 IMAGE (2 EN, 2 VI) = 30 ----
    fake_en_text = [
        "Shocking! This miracle cure cures cancer in 3 days. Doctors hate it. Share before it's deleted!",
        "You won't believe what they don't want you to know: lemon water cures diabetes, no source needed.",
        "Miracle cure discovered in kitchen spice cures diabetes overnight! Share before it's deleted.",
        "Doctors hate this secret tea that cures cancer completely without hospital visits.",
        "What they don't want you to know about tap water: shocking truth! Share before deleted.",
        "Shocking! Unsourced study claims garlic oil cures cancer in one week, doctors hate it.",
        "Share before it's deleted: secret herbal extract is a miracle cure for every chronic disease.",
        "You won't believe what they don't want you to know about morning coffee and diabetes.",
        "Doctors hate this simple trick that cures diabetes in 48 hours. Share before it's deleted!",
        "Shocking revelation: miracle cure hidden from patients for decades! What they don't want you to know.",
        "You won't believe this shocking announcement made behind closed doors.",  # 0.30 (borderline)
        "Shocking update circulating online with no official confirmation yet.",  # 0.30 (borderline)
        "Click here to read the shocking miracle report! Telegram: +84 912 000 111",  # overlaps spam/fake
    ]
    fake_vi_text = [
        "Sốc! Lá cây này chữa khỏi hoàn toàn ung thư, bác sĩ giấu sự thật bị che giấu. Chia sẻ ngay trước khi bị xóa!",
        "Không thể tin nổi: uống nước chanh mỗi sáng chữa khỏi tiểu đường, sự thật bị che giấu.",
        "Bác sĩ giấu kín bí mật này: bài thuốc dân gian chữa khỏi hoàn toàn tiểu đường sau 5 ngày.",
        "Chia sẻ ngay trước khi bị xóa! Loại hạt rẻ tiền chữa khỏi ung thư mà bệnh viện không nói.",
        "Sốc! Sự thật bị che giấu về sữa hạt, bác sĩ giấu không cho bệnh nhân biết.",
        "Không thể tin nổi: uống mật ong pha gừng chữa khỏi hoàn toàn ung thư, chia sẻ ngay trước khi bị xóa!",
        "Bác sĩ giấu công thức nước ép chữa khỏi tiểu đường chỉ sau ba ngày dùng thử.",
        "Sự thật bị che giấu suốt 20 năm: thảo dược vườn nhà chữa khỏi hoàn toàn tiểu đường.",
        "Chia sẻ ngay trước khi bị xóa: cảnh báo sốc về loại thuốc mà bác sĩ giấu bệnh nhân.",
        "Sốc! Tin đồn lan truyền cho rằng nước muối ấm chữa khỏi ung thư không cần thuốc.",
        "Sốc! Thông tin chưa kiểm chứng đang lan truyền rất nhanh trên mạng xã hội.",  # 0.30 (borderline)
        "Không thể tin nổi câu chuyện kỳ lạ vừa được chia sẻ tối qua.",  # 0.30 (borderline)
        "Thông tin nội bộ chưa có nguồn dẫn chính thức từ cơ quan y tế.",  # 0.00 (paraphrased fake news)
    ]
    fake_images = [
        ("f-img-en-01", "en", "MIRACLE CURE DOCTORS HATE!", "Cures cancer in 3 days — share before deleted", (95, 45, 135)),
        ("f-img-en-02", "en", "SHOCKING TRUTH HIDDEN!", "What they don't want you to know about diabetes", (85, 40, 125)),
        ("f-img-vi-01", "vi", "BÁC SĨ GIẤU SỰ THẬT!", "Chữa khỏi hoàn toàn tiểu đường — chia sẻ ngay trước khi bị xóa", (95, 45, 135)),
        ("f-img-vi-02", "vi", "SỐC! LÁ CÂY CHỮA UNG THƯ", "Sự thật bị che giấu — không thể tin nổi", (85, 40, 125)),
    ]

    for i, txt in enumerate(fake_en_text, 1):
        samples.append({"id": f"f-en-{i:02d}", "label": "FAKE_NEWS", "lang": "en", "source": "TEXT", "text": txt})
    for i, txt in enumerate(fake_vi_text, 1):
        samples.append({"id": f"f-vi-{i:02d}", "label": "FAKE_NEWS", "lang": "vi", "source": "TEXT", "text": txt})
    for sid, lang, title, sub, bg in fake_images:
        rel = f"images/{sid}.png"
        _render_png(ROOT / rel, title, sub, bg)
        samples.append({"id": sid, "label": "FAKE_NEWS", "lang": lang, "source": "IMAGE", "ocrText": f"{title} — {sub}", "image": rel})

    # ---- GAMBLING_AD: 20 TEXT (10 EN, 10 VI) + 10 IMAGE (5 EN, 5 VI) = 30 ----
    gamb_en_text = [
        "Join the top online casino tonight and get 200% welcome bonus and free spins!",
        "Live sports betting odds updated every minute — bet now on Premier League fixtures.",
        "Play blackjack and roulette at our online casino with instant withdrawals and jackpot prizes.",
        "New members at 8xbet receive 100 free spins and sports betting cashback every week.",
        "Bet now on tonight's derby with boosted odds at our trusted online casino.",
        "Huge jackpot waiting for you at kubet — sign up for daily free spins and live tables.",
        "Best sports betting platform for international football, bet now for instant payout.",
        "Claim your 150% online casino bonus and spin the jackpot wheel today.",
        "Join jun88 sports betting and enjoy zero-fee deposits plus 50 free spins.",
        "Win a massive jackpot with free spins every Friday!",  # 0.40 (soft only, tests MEDIUM vs HIGH)
    ]
    gamb_vi_text = [
        "Kèo bóng hôm nay cực thơm tại nhà cái uy tín, hoàn trả 1.5% mỗi ngày!",
        "Đăng ký tài khoản fb88 nhận ngay khuyến mãi nạp đầu và chơi tài xỉu trực tuyến.",
        "Soi kèo nhà cái chuẩn xác 99% — vào ngay kubet để nhận thưởng thành viên mới.",
        "Nổ hũ đổi thưởng cực khủng tại w88, nhà cái hàng đầu châu Á.",
        "Chơi bắn cá đổi thưởng và tài xỉu online tại jun88, rút tiền trong 3 phút.",
        "Cập nhật kèo bóng đá ngoại hạng Anh tại 188bet, hoàn trả 2% không giới hạn.",
        "Tham gia hi88 và new88 nhận quà tân thủ, chơi lô đề và nổ hũ mỗi ngày.",
        "Nhà cái f8bet tặng code miễn phí cho thành viên mới chơi tài xỉu.",
        "Săn hũ jackpot thắng lớn mỗi tối cùng shbet và 789bet.",
        "Thắng lớn mỗi ngày với vòng quay jackpot hoàn trả 10%!",  # 0.40 (soft only)
    ]
    gamb_images = [
        ("g-img-en-01", "en", "BET NOW — ONLINE CASINO", "200% welcome bonus + free spins every day", (170, 20, 20)),
        ("g-img-en-02", "en", "SPORTS BETTING JACKPOT", "Join 8xbet today for instant payouts", (155, 25, 25)),
        ("g-img-en-03", "en", "LIVE CASINO & FREE SPINS", "Play at Kubet online casino tonight", (165, 15, 30)),
        ("g-img-en-04", "en", "PREMIER LEAGUE SPORTS BETTING", "Bet now at 188bet with boosted odds", (150, 20, 25)),
        ("g-img-en-05", "en", "JACKPOT FREE SPINS", "Massive weekend jackpot bonus!", (140, 25, 25)),  # 0.40 soft
        ("g-img-vi-01", "vi", "KÈO BÓNG 88 — THẮNG LỚN", "Hoàn trả 10% tại nhà cái uy tín", (175, 10, 10)),
        ("g-img-vi-02", "vi", "NHÀ CÁI FB88 SỐ 1", "Tài xỉu nổ hũ đổi thưởng cực nhanh", (160, 15, 20)),
        ("g-img-vi-03", "vi", "KUBET — KU CASINO", "Soi kèo nhà cái tặng thưởng nạp đầu", (170, 20, 15)),
        ("g-img-vi-04", "vi", "JUN88 — HI88 — NEW88", "Bắn cá đổi thưởng, lô đề siêu tốc", (155, 15, 20)),
        ("g-img-vi-05", "vi", "W88 KÈO BÓNG ĐÊM NAY", "Thắng lớn nhận ngay khuyến mãi VIP", (165, 20, 20)),
    ]

    for i, txt in enumerate(gamb_en_text, 1):
        samples.append({"id": f"g-en-{i:02d}", "label": "GAMBLING_AD", "lang": "en", "source": "TEXT", "text": txt})
    for i, txt in enumerate(gamb_vi_text, 1):
        samples.append({"id": f"g-vi-{i:02d}", "label": "GAMBLING_AD", "lang": "vi", "source": "TEXT", "text": txt})
    for sid, lang, title, sub, bg in gamb_images:
        rel = f"images/{sid}.png"
        _render_png(ROOT / rel, title, sub, bg)
        samples.append({"id": sid, "label": "GAMBLING_AD", "lang": lang, "source": "IMAGE", "ocrText": f"{title} — {sub}", "image": rel})

    return samples


def main() -> None:
    samples = build_samples()
    assert len(samples) == 120, f"Expected 120 samples, got {len(samples)}"
    OUT_JSONL.write_text(
        "\n".join(json.dumps(s, ensure_ascii=False) for s in samples) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(samples)} samples to {OUT_JSONL} and rendered images in {IMG_DIR}")


if __name__ == "__main__":
    main()

import pytesseract
from PIL import Image

from dotenv import load_dotenv
load_dotenv()

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def extract_from_image(file_path: str) -> tuple[str, float]:
    """Extract text from an image file using pytesseract — single OCR pass."""
    try:
        image = Image.open(file_path)

        data = pytesseract.image_to_data(
            image,
            output_type=pytesseract.Output.DICT
        )

        # Reconstruct text from the same OCR pass instead of calling
        # image_to_string() separately — avoids running Tesseract twice.
        words = [w for w in data["text"] if w.strip()]
        text = " ".join(words)

        confidences = [
            int(c) for c in data["conf"] if str(c) != "-1"
        ]
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        return text.strip(), round(avg_confidence, 2)

    except Exception as e:
        raise RuntimeError(f"Image OCR failed: {str(e)}")
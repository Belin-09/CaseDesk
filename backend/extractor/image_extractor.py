import pytesseract
from PIL import Image

from dotenv import load_dotenv
load_dotenv()

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def extract_from_image(file_path: str) -> tuple[str, float]:
    """Extract text from an image file using pytesseract."""
    try:
        image = Image.open(file_path)

        data = pytesseract.image_to_data(
            image,
            output_type=pytesseract.Output.DICT
        )
        text = pytesseract.image_to_string(image)

        confidences = [
            float(c) for c in data["conf"] if str(c) != "-1"
        ]
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        return text.strip(), round(avg_confidence, 2)

    except Exception as e:
        raise RuntimeError(f"Image OCR failed: {str(e)}")
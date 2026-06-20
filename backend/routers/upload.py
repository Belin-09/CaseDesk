import os
import uuid
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
from models import Case, AuditLog, CaseFile
from auth import get_current_user
from extractor.detect import detect_file_type, is_allowed, extract_text
from extractor.field_parser import parse_fields, count_extracted_fields
from validator import validate_extraction
from extractor.folder_scanner import get_case_folders, process_case_folder, get_folder_fingerprint
from pydantic import BaseModel
from datetime import datetime

router = APIRouter(prefix="/upload", tags=["Upload"])

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

MAX_FILE_SIZE = 20 * 1024 * 1024  # 20MB

class ScanFolderRequest(BaseModel):
    root_path: str

@router.post("/")
async def upload_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    # 1. Validate extension
    if not is_allowed(file.filename):
        raise HTTPException(
            status_code=400,
            detail="File type not allowed. Accepted: pdf, docx, jpg, jpeg, png"
        )

    # 2. Read + size check
    contents = await file.read()
    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail="File too large. Maximum size is 20MB"
        )

    # 3. Save to disk
    ext = os.path.splitext(file.filename)[1].lower()
    unique_name = f"{uuid.uuid4().hex}{ext}"
    file_path = os.path.join(UPLOAD_DIR, unique_name)
    relative_path = f"uploads/{unique_name}"

    with open(file_path, "wb") as f:
        f.write(contents)

    # 4. Detect file type
    file_type = detect_file_type(file.filename)

    # 5. Extract text
    raw_text = ""
    ocr_confidence = None
    extraction_exception = None

    try:
        raw_text, ocr_confidence = extract_text(file_path, file_type)
    except Exception as e:
        extraction_exception = str(e)

    # 6. Parse fields
    fields = {}
    if not extraction_exception and raw_text:
        try:
            fields = parse_fields(raw_text)
        except Exception as e:
            extraction_exception = str(e)

    # 7. Validate
    error_flag, error_reason = validate_extraction(
        raw_text=raw_text,
        fields=fields,
        ocr_confidence=ocr_confidence,
        extraction_exception=extraction_exception
    )

    # 8. Save to DB
    case = Case(
        file_name=file.filename,
        file_path=relative_path,
        uploaded_by=current_user.username,
        raw_text=raw_text,
        officer=fields.get("officer"),
        date=fields.get("date"),
        location=fields.get("location"),
        incident_type=fields.get("incident_type"),
        complainant=fields.get("complainant"),
        suspect=fields.get("suspect"),
        evidence=fields.get("evidence"),
        notes=fields.get("notes"),
        status="open",
        error_flag=error_flag,
        error_reason=error_reason,
    )
    db.add(case)
    db.commit()
    db.refresh(case)

    # 9. Audit log
    log = AuditLog(
        username=current_user.username,
        action="UPLOADED_FILE",
        case_id=case.id,
        details=f"Uploaded {file.filename} ({file_type})"
    )
    db.add(log)
    db.commit()

    # 10. Build response
    return {
        "message": "File processed successfully",
        "case_id": case.id,
        "file_name": file.filename,
        "file_type": file_type,
        "uploaded_by": current_user.username,
        "fields_extracted": count_extracted_fields(fields),
        "error_flag": error_flag,
        "error_reason": error_reason,
        "ocr_confidence": ocr_confidence,
        "extracted_fields": {
            "officer": fields.get("officer"),
            "date": fields.get("date"),
            "location": fields.get("location"),
            "incident_type": fields.get("incident_type"),
            "complainant": fields.get("complainant"),
            "suspect": fields.get("suspect"),
            "evidence": fields.get("evidence"),
            "notes": fields.get("notes"),
        }
    }

@router.post("/scan-folder")
def scan_folder(
    payload: ScanFolderRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    root_path = payload.root_path
    if not root_path:
        raise HTTPException(status_code=400, detail="root_path is required")

    if not os.path.exists(root_path):
        raise HTTPException(status_code=400, detail=f"Path does not exist: {root_path}")

    # Get all case folders
    try:
        case_folders = get_case_folders(root_path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    results = {
        "total_found": len(case_folders),
        "processed": 0,
        "reprocessed": 0,
        "skipped": 0,
        "failed": 0,
        "cases": []
    }

    for folder in case_folders:
        case_name = folder["case_name"]
        case_path = folder["case_path"]

        fingerprint = get_folder_fingerprint(case_path)

        existing = db.query(Case).filter(Case.source_folder == case_path).first()

        if existing:
            print(f"DB last_modified: {existing.last_modified}")
            print(f"Fresh last_modified: {fingerprint['last_modified']}")
            print(f"DB file_count: {existing.file_count}")
            print(f"Fresh file_count: {fingerprint['file_count']}")
            unchanged = (
                existing.file_count == fingerprint["file_count"]
                and existing.last_modified == fingerprint["last_modified"]
            )
            if unchanged:
                results["skipped"] += 1
                results["cases"].append({
                    "case_name": case_name,
                    "status": "skipped",
                    "reason": "No changes detected"
                })
                continue
            else:
                # Folder changed — reprocess and UPDATE existing case
                try:
                    data = process_case_folder(case_name, case_path)

                    existing.file_name = data["file_name"]
                    existing.raw_text = data["raw_text"]
                    existing.officer = data["officer"]
                    existing.date = data["date"]
                    existing.location = data["location"]
                    existing.incident_type = data["incident_type"]
                    existing.complainant = data["complainant"]
                    existing.suspect = data["suspect"]
                    existing.evidence = data["evidence"]
                    existing.notes = data["notes"]
                    existing.error_flag = data["error_flag"]
                    existing.error_reason = data["error_reason"]
                    existing.file_count = fingerprint["file_count"]
                    existing.last_modified = fingerprint["last_modified"]
                    existing.updated_at = datetime.utcnow()

                    # Replace old per-file records with fresh ones
                    db.query(CaseFile).filter(CaseFile.case_id == existing.id).delete()
                    for fr in data["file_records"]:
                        case_file = CaseFile(
                            case_id=existing.id,
                            file_name=fr["file_name"],
                            file_path=fr["file_path"],
                            file_type=fr["file_type"],
                            raw_text=fr["raw_text"],
                            ocr_confidence=fr["ocr_confidence"],
                            extraction_error=fr["extraction_error"],
                        )
                        db.add(case_file)

                    db.commit()

                    log = AuditLog(
                        username=current_user.username,
                        action="REPROCESSED_FOLDER",
                        case_id=existing.id,
                        details=f"Reprocessed {case_name} due to folder changes"
                    )
                    db.add(log)
                    db.commit()

                    results["reprocessed"] += 1
                    results["cases"].append({
                        "case_name": case_name,
                        "case_id": existing.id,
                        "status": "reprocessed",
                        "fields_extracted": data["fields_extracted"],
                        "error_flag": data["error_flag"],
                        "error_reason": data["error_reason"],
                    })

                except Exception as e:
                    results["failed"] += 1
                    results["cases"].append({
                        "case_name": case_name,
                        "status": "failed",
                        "reason": str(e)
                    })
                continue

        # New folder — process normally
        try:
            data = process_case_folder(case_name, case_path)

            case = Case(
                case_name=data["case_name"],
                source_folder=data["source_folder"],
                file_name=data["file_name"],
                file_path=data["file_path"],
                uploaded_by=current_user.username,
                raw_text=data["raw_text"],
                officer=data["officer"],
                date=data["date"],
                location=data["location"],
                incident_type=data["incident_type"],
                complainant=data["complainant"],
                suspect=data["suspect"],
                evidence=data["evidence"],
                notes=data["notes"],
                status="open",
                error_flag=data["error_flag"],
                error_reason=data["error_reason"],
                file_count=fingerprint["file_count"],
                last_modified=fingerprint["last_modified"],
            )
            db.add(case)
            db.commit()
            db.refresh(case)

            for fr in data["file_records"]:
                case_file = CaseFile(
                    case_id=case.id,
                    file_name=fr["file_name"],
                    file_path=fr["file_path"],
                    file_type=fr["file_type"],
                    raw_text=fr["raw_text"],
                    ocr_confidence=fr["ocr_confidence"],
                    extraction_error=fr["extraction_error"],
                )
                db.add(case_file)
            db.commit()

            log = AuditLog(
                username=current_user.username,
                action="SCANNED_FOLDER",
                case_id=case.id,
                details=f"Scanned {case_name}"
            )
            db.add(log)
            db.commit()

            results["processed"] += 1
            results["cases"].append({
                "case_name": case_name,
                "case_id": case.id,
                "status": "processed",
                "fields_extracted": data["fields_extracted"],
                "error_flag": data["error_flag"],
                "error_reason": data["error_reason"],
            })

        except Exception as e:
            results["failed"] += 1
            results["cases"].append({
                "case_name": case_name,
                "status": "failed",
                "reason": str(e)
            })
    return results
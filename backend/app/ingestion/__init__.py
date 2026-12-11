"""Getting resumes into the system (logic only; the endpoints are in app/api):
  upload -> stored file -> text -> AI -> checked data -> saved candidate.

  upload.py       upload checks (size, real type), ZIP expansion, duplicate files, batched inserts
  extractor.py    PDF / DOCX / DOC / RTF -> text (DOC and RTF via LibreOffice; pictures via OCR)
  parser.py       AI step: resume text -> structured resume (JSON schema, prompt, OpenAI call)
  validator.py    strict checks on the AI's answer (dates, numbers, contacts, lists)
  normalizer.py   skill / location / college ids, job durations, total experience
  saver.py        duplicate-person check + writing all candidate rows in one transaction
  worker.py       background worker running these steps for queued uploads
  deletion.py     deleting a resume or a whole import everywhere (S3, rows, candidate)
"""

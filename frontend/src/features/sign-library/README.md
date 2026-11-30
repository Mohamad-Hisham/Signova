# Sign Library

The browser loads the versioned JSON catalogue from `GET /api/v1/sign-library` using `VITE_API_BASE_URL`. The route is available when the backend is running, independently of model readiness. Users can search in Arabic and English, filter by sign type and category, and open a letter photo or word video. The catalogue describes dataset signs. The translator advertises its own supported subset and readiness.

## Content sources

- **31 alphabet photos.** Each matches an AASL31 model class and comes from the RGB Arabic Alphabets archive used for training. The catalogue records the original filename and credits the dataset authors. Published examples are cropped to the hand, resized, and saved as WebP without changing the source orientation. Kaggle's listing reports CC BY-SA 4.0. The authors' paper specifies CC BY-NC-SA 4.0, so these samples carry the paper's noncommercial terms. [Dataset listing](https://www.kaggle.com/datasets/muhammadalbrham/rgb-arabic-alphabets-sign-language-dataset) · [Authors' paper](https://arxiv.org/pdf/2301.11932) · [Photo license](https://creativecommons.org/licenses/by-nc-sa/4.0/)
- **100 word videos.** Entries use KArSL-100 IDs 0071–0170 and the publisher's bilingual workbook. The display labels correct obvious workbook spelling and translation issues. Each entry references the corresponding public KArSL sample hosted by Digital Fingers. All 100 published clip files were checked against the pinned source commit. Videos load as their cards enter the viewport, play muted on a loop, and pause when scrolled out of view. Opening a word card enlarges its player and shows the source links. [KArSL dataset](https://hamzah-luqman.github.io/KArSL/) · [Publisher's label workbook](https://docs.google.com/spreadsheets/d/1ods37SoSbuQ5LE_tlYLZEn3Sx5D_ROoe/edit) · [Sample host and KArSL credit](https://github.com/Digital-Fingers-Team/sli-ai/tree/beb2106ac24628d5d37f1fbb643b3bb3fba7fe3c#credits)

## Maintaining entries

The Words tab shows the classifier's 30 evaluated signs first, in descending
held-out signer accuracy. Tied signs follow the saved report order. The other
70 signs follow in catalogue order. [Word model evaluation](../../../../ml/words/reports/karsl_vocab_v1.ipynb)

Edit the catalogue and keep the original ID stable. Include the Arabic display text, English gloss, category, and any search aliases. The media entry takes an image or video URL. Set `external: true` for videos on a third-party host and include the source link. The FastAPI server serves the packaged alphabet images. [JSON catalogue](../../../../backend/app/resources/sign_library.json) · [Response schema](../../api/contracts.ts) · [Alphabet samples](../../../../backend/app/resources/sign_library_media/alphabet)

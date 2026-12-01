from flask import Flask, request, send_file
import pandas as pd
import os
from io import BytesIO
from datetime import datetime

app = Flask(__name__)

UPLOAD_FOLDER = "uploads"
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)


def text_col(df, column):
    if column in df.columns:
        return df[column].fillna('').astype(str)
    return pd.Series('', index=df.index)


def normalize_country_series(series):
    country = series.fillna('').astype(str).str.strip()
    key = country.str.upper().str.replace('.', '', regex=False)

    country_map = {
        '': 'CA',
        'CANADA': 'CA',
        'CAN': 'CA',
        'CA': 'CA',
        'USA': 'US',
        'US': 'US',
        'UNITED STATES': 'US',
        'UNITED STATES OF AMERICA': 'US',
        'U S A': 'US',
    }

    return key.map(country_map).fillna(key)


def normalize_state_series(series):
    state = series.fillna('').astype(str).str.upper().str.strip()

    state_map = {
        'PQ': 'QC',
        'QUEBEC': 'QC',
        'QUÉBEC': 'QC',
        'ONTARIO': 'ON',
    }

    return state.replace(state_map)


def infer_canadian_state_from_postal(postal_code):
    first = str(postal_code or '').strip().upper()[:1]

    postal_map = {
        'A': 'NL',
        'B': 'NS',
        'C': 'PE',
        'E': 'NB',
        'G': 'QC',
        'H': 'QC',
        'J': 'QC',
        'K': 'ON',
        'L': 'ON',
        'M': 'ON',
        'N': 'ON',
        'P': 'ON',
        'R': 'MB',
        'S': 'SK',
        'T': 'AB',
        'V': 'BC',
        'X': 'NT',
        'Y': 'YT',
    }

    return postal_map.get(first, '')


def read_uploaded_file(file):
    filename = file.filename.lower()

    if filename.endswith(('.xlsx', '.xls')):
        return pd.read_excel(file)

    if filename.endswith('.csv'):
        raw = file.read()

        for encoding in ['utf-16', 'utf-8-sig', 'latin1']:
            try:
                text = raw.decode(encoding)
                separator = '\t' if '\t' in text.splitlines()[0] else ','
                return pd.read_csv(BytesIO(raw), sep=separator, encoding=encoding)
            except Exception:
                continue

    raise ValueError("Unsupported file type. Please upload an Excel or CSV file.")


@app.route('/')
def upload_page():
    return '''
    <!doctype html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Upload File</title>
        <style>
            body {
                font-family: Arial, sans-serif;
                background-color: #0b1623;
                color: white;
                text-align: center;
                padding: 50px;
            }
            h2 {
                color: #ccfc4c;
            }
            form {
                background-color: #1e2a38;
                padding: 20px;
                border-radius: 10px;
                display: inline-block;
                margin-top: 20px;
            }
            input, button {
                padding: 10px;
                margin: 10px;
                border: none;
                border-radius: 5px;
                font-size: 16px;
            }
            button {
                background-color: #ccfc4c;
                color: #0b1623;
                font-weight: bold;
                cursor: pointer;
            }
            button:hover {
                background-color: #b6e640;
            }
            img {
                max-width: 500px;
                margin-bottom: 50px;
            }
        </style>
    </head>
    <body>
        <img src="https://www.solidxperts.com/wp-content/uploads/2024/05/Logo-lime.png" alt="SolidXperts Logo">
        <h2>Upload the SW Leads Excel or CSV File for Processing</h2>
        <form action="/upload" method="post" enctype="multipart/form-data">
            <input type="file" name="file" required>
            <button type="submit">Upload and Process</button>
        </form>
    </body>
    </html>
    '''


@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return "No file part"

    file = request.files['file']

    if file.filename == '':
        return "No selected file"

    if file:
        try:
            df = read_uploaded_file(file)
        except ValueError as error:
            return str(error)

        df.columns = [str(col).strip() for col in df.columns]

        df.rename(columns={
            'Lead Rating': 'Rating',
            'Job Level': 'Title',
            'AccountType': 'Lead Type',
            'Product': 'Object of Interest',
            'Source': 'Event',
            'CompanyName': 'Company',
            'AddressLine1': 'Address',
            'State': 'State Code',
            'Country/Region': 'Country Code',
            'ContactPhone': 'Phone',
            'EmailAddress': 'Email',
            'Reason for Elevation': 'Description',
            'Lead Id': 'Partner Lead ID'
        }, inplace=True)

        # Empty columns are read as float64; force text columns that get string values to object dtype
        for col in ['Rating', 'Description MKtg']:
            if col in df.columns:
                df[col] = df[col].astype(object)

        if 'Country Code' not in df.columns:
            df['Country Code'] = 'CA'

        df['Country Code'] = normalize_country_series(df['Country Code'])

        if 'State Code' not in df.columns:
            df['State Code'] = ''

        df['State Code'] = normalize_state_series(df['State Code'])

        if 'Postal Code' in df.columns:
            blank_state_ca = (
                df['State Code'].eq('')
                & df['Country Code'].eq('CA')
            )

            df.loc[blank_state_ca, 'State Code'] = (
                df.loc[blank_state_ca, 'Postal Code']
                .apply(infer_canadian_state_from_postal)
            )

        df['Language'] = 'en'
        df.loc[df['State Code'].eq('QC'), 'Language'] = 'fr'

        df['Lead Source'] = 'Piste SolidWorks'
        df['Lead Source'] = df['Lead Source'].astype(str).str.strip()

        if 'Phone' in df.columns:
            # Keep empty phones empty (no placeholder number)
            df['Phone'] = df['Phone'].fillna('').astype(str).str.replace(r'[()\s-]', '', regex=True)
            df.loc[df['Phone'].str.lower().isin(['nan', 'none']), 'Phone'] = ''

        if 'Email' in df.columns:
            df['Email'] = df['Email'].fillna('noemail@gmail.com')

        if 'Company' in df.columns:
            df['Company'] = df['Company'].fillna('NA')

        if 'Event' in df.columns and 'Rating' in df.columns:
            df.loc[
                df['Event'].astype(str).str.contains(r'edrawings.*activation', case=False, regex=True, na=False),
                'Rating'
            ] = 'Cold'

        if 'Rating' in df.columns:
            df['Rating'] = df['Rating'].replace({
                '5 - very cold': 'Cold',
                'very cold': 'Cold',
                '5 - Very Cold': 'Cold',
                'cold': 'Cold'
            })

        keywords = ['RAQ', 'RAC', 'RAD', 'SWOPT']
        if 'Event' in df.columns and 'Rating' in df.columns:
            df.loc[
                df['Event'].astype(str).str.contains('|'.join(keywords), case=False, na=False),
                'Rating'
            ] = 'Hot'

        if 'Rating' in df.columns:
            df['Rating'] = df['Rating'].fillna('Warm')

        if 'Event' in df.columns:
            df['eDrawing Activation'] = df['Event'].astype(str).str.contains(
                r'edrawings.*activation',
                case=False,
                regex=True,
                na=False
            )
        else:
            df['eDrawing Activation'] = False

        # Owner ID logic
        OWNER_EDUCATION_QC_OR_US = '005F0000001YpKKIA0'
        OWNER_EDUCATION_CA_EN = '0056e00000CxMIOAA3'
        OWNER_PROSPECT_QC_FR = '0052A000009M9XZQA0'
        OWNER_PROSPECT_EN_US_OC = '0052A000008bPVqQAM'

        df['Owner ID'] = ''

        if 'Lead Type' in df.columns:
            state = df['State Code'].fillna('').astype(str).str.upper().str.strip()
            country = df['Country Code'].fillna('').astype(str).str.upper().str.strip()
            lead_type = df['Lead Type'].fillna('').astype(str).str.strip()
            lead_type_lower = lead_type.str.lower()

            email_text = text_col(df, 'Email').str.lower()
            company_text = text_col(df, 'Company').str.lower()
            title_text = (
                text_col(df, 'Title') + ' ' +
                text_col(df, 'JobTitle')
            ).str.lower()

            education_text = (
                email_text + ' ' +
                company_text + ' ' +
                title_text
            )

            is_educational = (
                lead_type_lower.str.contains(
                    r'\beducation(?:al)?\b|\bedu\b',
                    regex=True,
                    na=False
                )
                | education_text.str.contains(
                    r'\b(student|professor|teacher|instructor|faculty|educator|academic|university|college|school|institute|institutional|polytechnic|academy|campus)\b',
                    regex=True,
                    na=False
                )
                | email_text.str.contains(
                    r'@[^@\s]*\.edu\b|@[^@\s]*\.ac\.[a-z]{2}\b|@(?:student|students|faculty|school|college|university)\.',
                    regex=True,
                    na=False
                )
            )

            is_prospect_or_commercial = (
                lead_type_lower.eq('prospect')
                | lead_type_lower.eq('commercial')
                | lead_type_lower.str.contains('prospect', na=False)
            )

            is_quebec = state.eq('QC')
            is_us = country.eq('US')
            is_canada = country.eq('CA')

            df.loc[
                is_educational & (is_quebec | is_us),
                'Owner ID'
            ] = OWNER_EDUCATION_QC_OR_US

            df.loc[
                is_educational & ~is_quebec & is_canada,
                'Owner ID'
            ] = OWNER_EDUCATION_CA_EN

            df.loc[
                is_prospect_or_commercial & ~is_educational & is_quebec,
                'Owner ID'
            ] = OWNER_PROSPECT_QC_FR

            df.loc[
                is_prospect_or_commercial & ~is_educational & ~is_quebec,
                'Owner ID'
            ] = OWNER_PROSPECT_EN_US_OC

        # Normalize Educational and Commercial Lead Type after Owner ID assignment
        if 'Lead Type' in df.columns:
            df['Lead Type'] = df['Lead Type'].astype(str).str.strip()
            df['Lead Type'] = df['Lead Type'].replace({
                'Educational': 'Prospect',
                'Educational Prospect': 'Prospect',
                'Commercial': 'Prospect'
            })

        if 'Description MKtg' not in df.columns:
            df['Description MKtg'] = ''

        if 'Prospect Lead Reassignment' in df.columns:
            mask = df['Prospect Lead Reassignment'].astype(str).str.upper().str.strip() == 'Y'

            df.loc[mask, 'Description MKtg'] = (
                df.loc[mask, 'Description MKtg']
                .fillna('')
                .apply(
                    lambda x: 'Reassigned Lead'
                    if str(x).strip() == ''
                    else (
                        x if 'Reassigned Lead' in str(x)
                        else f"{x}; Reassigned Lead"
                    )
                )
            )

        today_date = datetime.today().strftime('%Y-%m-%d')
        filename = f"lead SW {today_date}.xlsx"

        output = BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            df.to_excel(writer, index=False, sheet_name='Processed Data')

        output.seek(0)

        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )


if __name__ == '__main__':
    app.run(debug=True)

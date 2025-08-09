from typing import Any, Dict, List


MICROWAVE_BOM_HTS = [
    # Finished goods and components (6-digit where applicable)
    "851650", "850440", "850431", "853400", "853222", "853321", "854231",
    "853120", "850110", "854449", "853650", "681410", "680610", "701349",
    "392690", "721933", "720916", "390720", "700729",
]

DEFAULT_COUNTRIES_ISO_NUMERIC = [
    "840",  # USA
    "156",  # China
    "484",  # Mexico
    "764",  # Thailand
    "158",  # Taiwan
    "458",  # Malaysia
    "704",  # Vietnam
    "356",  # India
]


def build_basic_import_query(years: List[str]) -> Dict[str, Any]:
    return {
        "savedQueryName": "",
        "savedQueryDesc": "",
        "isOwner": True,
        "runMonthly": False,
        "reportOptions": {
            "tradeType": "Import",
            "classificationSystem": "HTS",
        },
        "searchOptions": {
            "MiscGroup": {
                "districts": {
                    "aggregation": "Aggregate District",
                    "districtGroups": {"userGroups": []},
                    "districts": [],
                    "districtsExpanded": [{"name": "All Districts", "value": "all"}],
                    "districtsSelectType": "all",
                },
                "importPrograms": {
                    "aggregation": None,
                    "importPrograms": [],
                    "programsSelectType": "all",
                },
                "extImportPrograms": {
                    "aggregation": "Aggregate CSC",
                    "extImportPrograms": [],
                    "extImportProgramsExpanded": [],
                    "programsSelectType": "all",
                },
                "provisionCodes": {
                    "aggregation": "Aggregate RPCODE",
                    "provisionCodesSelectType": "all",
                    "rateProvisionCodes": [],
                    "rateProvisionCodesExpanded": [],
                },
            },
            "commodities": {
                "aggregation": "Aggregate Commodities",
                "codeDisplayFormat": "YES",
                "commodities": [],
                "commoditiesExpanded": [],
                "commoditiesManual": "",
                "commodityGroups": {"systemGroups": [], "userGroups": []},
                "commoditySelectType": "all",
                "granularity": "6",
                "groupGranularity": None,
                "searchGranularity": None,
            },
            "componentSettings": {
                "dataToReport": ["CONS_FIR_UNIT_QUANT"],
                "scale": "1",
                "timeframeSelectType": "fullYears",
                "years": years,
                "startDate": None,
                "endDate": None,
                "startMonth": None,
                "endMonth": None,
                "yearsTimeline": "Annual",
            },
            "countries": {
                "aggregation": "Aggregate Countries",
                "countries": [],
                "countriesExpanded": [{"name": "All Countries", "value": "all"}],
                "countriesSelectType": "all",
                "countryGroups": {"systemGroups": [], "userGroups": []},
            },
        },
        "sortingAndDataFormat": {
            "DataSort": {"columnOrder": [], "fullColumnOrder": [], "sortOrder": []},
            "reportCustomizations": {
                "exportCombineTables": False,
                "showAllSubtotal": True,
                "subtotalRecords": "",
                "totalRecords": "20000",
                "exportRawData": False,
            },
        },
    }


def normalize_hts_list(hts_list: List[str]) -> List[str]:
    out: List[str] = []
    for h in hts_list:
        h_clean = "".join(ch for ch in h if ch.isdigit())
        if len(h_clean) < 6:
            continue
        out.append(h_clean)
    return sorted(set(out)) 
#
#  Copyright 2026 by C Change Labs Inc. www.c-change-labs.com
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
#
import unittest
from unittest.mock import Mock, patch

import pydantic

from openepd.model.common import OpenEPDUnit
from openepd.model.epd import Epd
from openepd.model.specs import ConcreteV1
from openepd.model.specs.asphalt import AsphaltV1 as LegacyAsphaltV1
from openepd.model.specs.enums import AciExposureClass, CsaExposureClass, EnExposureClass
from openepd.model.specs.range.aggregates import AggregatesRangeV1
from openepd.model.specs.range.wood import WoodRangeV1
from openepd.model.specs.singular.asphalt import AsphaltV1
from openepd.model.specs.singular.cladding import InsulatedVinylSidingV1
from openepd.model.specs.singular.concrete import ConcretePavingV1
from openepd.model.specs.singular.finishes import AccessFlooringV1, CarpetV1, TilingV1
from openepd.model.specs.singular.masonry import AutoclavedAeratedConcreteV1
from openepd.model.specs.singular.network_infrastructure import PDUV1
from openepd.model.specs.singular.sheathing import CementitiousSheathingBoardV1
from openepd.model.validation.quantity import LengthMmStr


class SpecValidationTestCase(unittest.TestCase):
    @patch("openepd.model.validation.quantity.ExternalValidationConfig.QUANTITY_VALIDATOR")
    def test_before_quantity_validators_handle_optional_and_invalid_inputs(self, validator_mock: Mock) -> None:
        cases = (
            (ConcretePavingV1, "flexion_strength", "30 MPa", "MPa"),
            (InsulatedVinylSidingV1, "thickness", "1 mm", "m"),
            (CementitiousSheathingBoardV1, "cement_board_thickness", "10 mm", "m"),
            (PDUV1, "amperage", "1 A", "A"),
            (AccessFlooringV1, "rolling_load_10_pass", "1 N", "N"),
            (AccessFlooringV1, "rolling_load_10000_pass", "1 N", "N"),
            (CarpetV1, "yarn_weight", "1 g / m2", "g / m2"),
            (TilingV1, "thickness", "9 mm", "m"),
        )

        def validate_string(value: str, expected: str) -> None:
            if not isinstance(value, str):
                msg = "Quantity validator must receive a string"
                raise TypeError(msg)
            if value == "invalid":
                msg = "Invalid quantity"
                raise ValueError(msg)

        validator_mock.validate_unit_correctness.side_effect = validate_string
        validator_mock.validate_quantity_greater_or_equal.side_effect = validate_string
        validator_mock.validate_quantity_less_or_equal.side_effect = validate_string

        for model, field, valid_value, unit in cases:
            for data in ({}, {field: None}):
                with self.subTest(model=model.__name__, field=field, data=data):
                    validator_mock.reset_mock()
                    self.assertIsNone(getattr(model.model_validate(data), field))
                    validator_mock.validate_unit_correctness.assert_not_called()
                    validator_mock.validate_quantity_greater_or_equal.assert_not_called()
                    validator_mock.validate_quantity_less_or_equal.assert_not_called()

            with self.subTest(model=model.__name__, field=field, value=valid_value):
                validator_mock.reset_mock()
                self.assertEqual(getattr(model.model_validate({field: valid_value}), field), valid_value)
                validator_mock.validate_unit_correctness.assert_any_call(valid_value, unit)
                if model is CarpetV1:
                    validator_mock.validate_quantity_greater_or_equal.assert_any_call(valid_value, "0 g / m2")
                if model is TilingV1:
                    validator_mock.validate_quantity_less_or_equal.assert_called_once_with(valid_value, "50 mm")

            for value in ("invalid", 5, 0.5, {}, [], True):
                with self.subTest(model=model.__name__, field=field, value=value):
                    validator_mock.reset_mock()
                    with self.assertRaises(pydantic.ValidationError):
                        model.model_validate({field: value})
                    if not isinstance(value, str):
                        validator_mock.validate_unit_correctness.assert_not_called()
                        validator_mock.validate_quantity_greater_or_equal.assert_not_called()
                        validator_mock.validate_quantity_less_or_equal.assert_not_called()

            with patch("openepd.model.validation.quantity.ExternalValidationConfig.QUANTITY_VALIDATOR", None):
                for value in (None, valid_value):
                    with self.subTest(model=model.__name__, field=field, value=value, external_validator=False):
                        self.assertEqual(getattr(model.model_validate({field: value}), field), value)
                with (
                    self.subTest(model=model.__name__, field=field, external_validator=False),
                    self.assertRaises(pydantic.ValidationError),
                ):
                    model.model_validate({field: 5})

    @patch("openepd.model.validation.quantity.ExternalValidationConfig.QUANTITY_VALIDATOR")
    def test_before_quantity_bounds_are_enforced(self, validator_mock: Mock) -> None:
        msg = "Quantity outside allowed range"
        validator_mock.validate_quantity_greater_or_equal.side_effect = ValueError(msg)
        with self.assertRaises(pydantic.ValidationError):
            CarpetV1.model_validate({"yarn_weight": "-1 g / m2"})
        validator_mock.validate_quantity_greater_or_equal.assert_called_once_with("-1 g / m2", "0 g / m2")

        validator_mock.validate_quantity_less_or_equal.side_effect = ValueError(msg)
        with self.assertRaises(pydantic.ValidationError):
            TilingV1.model_validate({"thickness": "51 mm"})
        validator_mock.validate_quantity_less_or_equal.assert_called_once_with("51 mm", "50 mm")

    @patch("openepd.model.validation.quantity.ExternalValidationConfig.QUANTITY_VALIDATOR")
    def test_legacy_asphalt_aggregate_size_max_validation(self, validator_mock: Mock) -> None:
        def validate_unit(value: str, unit: str) -> None:
            if value == "5 kg":
                msg = "Invalid length unit"
                raise ValueError(msg)

        def validate_minimum(value: str, minimum: str) -> None:
            if value == "-5 mm":
                msg = "Length must be non-negative"
                raise ValueError(msg)

        validator_mock.validate_unit_correctness.side_effect = validate_unit
        validator_mock.validate_quantity_greater_or_equal.side_effect = validate_minimum

        for data in ({}, {"asphalt_aggregate_size_max": None}):
            with self.subTest(data=data):
                validator_mock.reset_mock()
                self.assertIsNone(LegacyAsphaltV1.model_validate(data).asphalt_aggregate_size_max)
                validator_mock.validate_unit_correctness.assert_not_called()
                validator_mock.validate_quantity_greater_or_equal.assert_not_called()

        for value in ("5 mm", "0.005 m", LengthMmStr("1 in")):
            with self.subTest(value=value):
                validator_mock.reset_mock()
                spec = LegacyAsphaltV1.model_validate({"asphalt_aggregate_size_max": value})
                self.assertEqual(spec.asphalt_aggregate_size_max, value)
                self.assertIsInstance(spec.asphalt_aggregate_size_max, LengthMmStr)
                self.assertEqual(validator_mock.validate_unit_correctness.call_count, 2)
                validator_mock.validate_unit_correctness.assert_called_with(value, OpenEPDUnit.m)
                validator_mock.validate_quantity_greater_or_equal.assert_called_once_with(value, "0 m")

        for value in ("5 kg", "-5 mm", 5, 0.5, {}, [], True):
            with self.subTest(value=value):
                validator_mock.reset_mock()
                with self.assertRaises(pydantic.ValidationError):
                    LegacyAsphaltV1.model_validate({"asphalt_aggregate_size_max": value})
                if not isinstance(value, str):
                    validator_mock.validate_unit_correctness.assert_not_called()
                    validator_mock.validate_quantity_greater_or_equal.assert_not_called()

    @patch("openepd.model.validation.quantity.ExternalValidationConfig.QUANTITY_VALIDATOR", None)
    def test_legacy_asphalt_aggregate_size_max_without_external_validator(self) -> None:
        for value in (None, "5 mm", "0.005 m"):
            with self.subTest(value=value):
                spec = LegacyAsphaltV1.model_validate({"asphalt_aggregate_size_max": value})
                self.assertEqual(spec.asphalt_aggregate_size_max, value)

        for value in (5, 0.5, {}, [], True):
            with self.subTest(value=value), self.assertRaises(pydantic.ValidationError):
                LegacyAsphaltV1.model_validate({"asphalt_aggregate_size_max": value})

    def test_exclusive_list_validation(self) -> None:
        ok_cases = (
            {"aci_exposure_classes": []},
            {"aci_exposure_classes": None},
            {"aci_exposure_classes": [AciExposureClass.F0]},
            {
                "aci_exposure_classes": [
                    AciExposureClass.F0,
                    AciExposureClass.W0,
                    AciExposureClass.C2,
                ]
            },
            {
                "csa_exposure_classes": [
                    CsaExposureClass.C_XL,
                    CsaExposureClass.C_1,
                    CsaExposureClass.N,
                ]
            },
            {"csa_exposure_classes": []},
            {"csa_exposure_classes": None},
            {"csa_exposure_classes": [CsaExposureClass.N]},
            {
                "en_exposure_classes": [
                    EnExposureClass.en206_X0,
                    EnExposureClass.en206_XC1,
                    EnExposureClass.en206_XD1,
                    EnExposureClass.en206_XS1,
                    EnExposureClass.en206_XF1,
                    EnExposureClass.en206_XA1,
                ]
            },
            {"en_exposure_classes": []},
            {"en_exposure_classes": None},
            {"en_exposure_classes": [EnExposureClass.en206_XA1]},
        )
        for case in ok_cases:
            ConcreteV1(**case)

        not_ok_cases = (
            {"aci_exposure_classes": [AciExposureClass.F0, AciExposureClass.F1]},
            {"aci_exposure_classes": [AciExposureClass.S0, AciExposureClass.S1]},
            {
                "csa_exposure_classes": [
                    CsaExposureClass.C_XL,
                    CsaExposureClass.C_1,
                    CsaExposureClass.C_2,
                ]
            },
            {"csa_exposure_classes": [CsaExposureClass.S_1, CsaExposureClass.S_2]},
            {
                "en_exposure_classes": [
                    EnExposureClass.en206_XC1,
                    EnExposureClass.en206_XC2,
                ]
            },
            {
                "en_exposure_classes": [
                    EnExposureClass.en206_XD1,
                    EnExposureClass.en206_XD2,
                ]
            },
        )
        for case in not_ok_cases:
            with self.assertRaises(pydantic.ValidationError):
                ConcreteV1(**case)

    def test_spec_backward_compatibility(self) -> None:
        old_spec_concrete = {
            "concrete": {
                "strength_28d": "2000 psi",
                "slump": "2 in",
                "strength_other": "3000 psi",
                "strength_other_d": 14,
                "w_c_ratio": 0.2,
                "aci_exposure_classes": ["aci.F1", "aci.S0"],
                "csa_exposure_classes": ["csa.C-1", "csa.N"],
                "en_exposure_classes": ["en206.X0", "en206.XF4"],
                "application": {
                    "fnd": True,
                    "sog": True,
                    "hrz": True,
                    "vrt_wall": True,
                    "vrt_column": True,
                    "vrt_other": True,
                    "sht": True,
                    "cdf": True,
                    "sac": True,
                    "pav": True,
                    "oil": True,
                    "grt": True,
                    "ota": True,
                },
                "options": {
                    "lightweight": True,
                    "scc": True,
                    "finishable": True,
                    "air": True,
                    "co2_entrain": True,
                    "white_cement": True,
                    "plc": True,
                    "fiber_reinforced": True,
                },
            }
        }
        expected_new_specs_concrete = Epd.model_validate(
            {
                "specs": {
                    **old_spec_concrete,
                    "Concrete": {
                        "strength_28d": "2000 psi",
                        "min_slump": "2 in",
                        "strength_other": "3000 psi",
                        "strength_other_d": 14,
                        "w_c_ratio": 0.2,
                        "aci_exposure_classes": ["aci.F1", "aci.S0"],
                        "csa_exposure_classes": ["csa.C-1", "csa.N"],
                        "en_exposure_classes": ["en206.X0", "en206.XF4"],
                        "application": {
                            "fnd": True,
                            "sog": True,
                            "hrz": True,
                            "vrt_wall": True,
                            "vrt_column": True,
                            "vrt_other": True,
                            "sht": True,
                            "cdf": True,
                            "sac": True,
                            "pav": True,
                            "oil": True,
                            "grt": True,
                            "ota": True,
                        },
                        "lightweight": True,
                        "self_consolidating": True,
                        "finishable": True,
                        "air_entrain": True,
                        "co2_entrain": True,
                        "white_cement": True,
                        "plc": True,
                        "fiber_reinforced": True,
                    },
                }
            }
        )

        old_spec_steel = {
            "steel": {
                "form_factor": "Sheet",
                "steel_composition": "Carbon",
                "Fy": "400 MPa",
                "making_route": {"bof": True},
                "ASTM": [{"short_name": "A36"}, {"short_name": "A572"}],
                "SAE": [{"short_name": "1020"}, {"short_name": "1045"}],
                "EN": [{"short_name": "S235JR"}, {"short_name": "S275JR"}],
                "options": {
                    "cold_finished": True,
                    "galvanized": True,
                    "epoxy": True,
                    "steel_fabricated": True,
                },
            }
        }
        expected_new_specs_steel = Epd.model_validate(
            {
                "specs": {
                    **old_spec_steel,
                    "Steel": {
                        "yield_tensile_str": "400 MPa",
                        "composition": "Carbon",
                        "cold_finished": True,
                        "galvanized": True,
                        "making_route": {"bof": True},
                        "astm_standards": [
                            {"short_name": "A36"},
                            {"short_name": "A572"},
                        ],
                        "sae_standards": [
                            {"short_name": "1020"},
                            {"short_name": "1045"},
                        ],
                        "en_standards": [
                            {"short_name": "S235JR"},
                            {"short_name": "S275JR"},
                        ],
                        "RebarSteel": {
                            "epoxy_coated": True,
                            "fabricated": True,
                        },
                    },
                }
            }
        )

        cases = (
            ("concrete", old_spec_concrete, expected_new_specs_concrete),
            ("steel", old_spec_steel, expected_new_specs_steel),
        )
        self.maxDiff = None
        for name, old, epd_expected in cases:
            with self.subTest(name=name):
                epd_actual = Epd.model_validate({"specs": old})

                specs_actual = epd_actual.specs.model_dump_json(
                    exclude_unset=True, exclude_none=True, exclude_defaults=True
                )
                specs_expected = epd_expected.specs.model_dump_json(
                    exclude_unset=True, exclude_none=True, exclude_defaults=True
                )

                self.assertEqual(specs_actual, specs_expected)

    def test_spec_backward_compatibility_prefers_new(self) -> None:
        specs = {
            "concrete": {"strength_28d": "2000 psi", "slump": "2 in", "w_c_ratio": 0.2},
            "Concrete": {
                "strength_28d": "3000 psi",  # value explicitly given - new prevails
                "min_slump": None,  # none, but explicitly given - new prevails
                # but w_c_ratio not given, so taking one from 'concrete' backup spec
            },
        }
        expected_specs = Epd.model_validate(
            {
                "specs": {
                    "Concrete": {
                        "strength_28d": "3000 psi",
                        "min_slump": None,
                        "w_c_ratio": 0.2,
                    }
                }
            }
        ).specs.Concrete.model_dump_json(exclude_unset=True, exclude_none=True, exclude_defaults=True)

        epd = Epd.model_validate({"specs": specs})
        actual_specs = epd.specs.Concrete.model_dump_json(exclude_unset=True, exclude_none=True, exclude_defaults=True)

        self.assertEqual(actual_specs, expected_specs)

    @patch("openepd.model.validation.quantity.ExternalValidationConfig.QUANTITY_VALIDATOR")
    def test_aac_thermal_conductivity_validation(self, validator_mock: Mock) -> None:
        """
        Test validation of the thermal_conductivity field in AutoclavedAeratedConcreteV1.

        Valid values should be accepted, and invalid values should raise ValidationError.
        """
        validate_unit_correctness_mock = Mock()
        validate_quantity_greater_or_equal_mock = Mock()
        validator_mock.validate_unit_correctness = validate_unit_correctness_mock
        validator_mock.validate_quantity_greater_or_equal = validate_quantity_greater_or_equal_mock
        AutoclavedAeratedConcreteV1(thermal_conductivity="1 W / (m * K)")
        validate_unit_correctness_mock.assert_called_once()
        validate_quantity_greater_or_equal_mock.assert_called_once()

    @patch("openepd.model.validation.quantity.ExternalValidationConfig.QUANTITY_VALIDATOR")
    def test_temperature_allows_negative_values(self, validator_mock: Mock) -> None:
        """
        Test that TemperatureCStr accepts negative values and does not invoke validate_quantity_greater_or_equal.

        Negative temperatures (e.g. -20 °C) are physically valid and must not be rejected.
        The VALIDATE_AT_LEAST_ZERO flag should be False for TemperatureCStr, so the
        greater-or-equal validator must never be called for temperature fields.
        """
        validate_unit_correctness_mock = Mock()
        validate_quantity_greater_or_equal_mock = Mock()
        validator_mock.validate_unit_correctness = validate_unit_correctness_mock
        validator_mock.validate_quantity_greater_or_equal = validate_quantity_greater_or_equal_mock

        # Negative temperature should be accepted without raising an error
        AsphaltV1(min_temperature="-20 degC")

        validate_unit_correctness_mock.assert_called_once()
        validate_quantity_greater_or_equal_mock.assert_not_called()

    def test_range_field_rejects_float_when_dict_expected(self) -> None:
        """Test that a RangeRatioFloat field rejects a plain float value."""
        with self.assertRaises(pydantic.ValidationError):
            AggregatesRangeV1(recycled_content=0.5)  # type: ignore[arg-type]

    def test_range_field_accepts_dict(self) -> None:
        """Test that a RangeRatioFloat field accepts a dict with min/max."""
        model = AggregatesRangeV1(recycled_content={"min": 0.1, "max": 0.5})  # type: ignore[arg-type]
        self.assertIsNotNone(model.recycled_content)
        self.assertEqual(model.recycled_content.min, 0.1)
        self.assertEqual(model.recycled_content.max, 0.5)

    def test_float_field_rejects_dict(self) -> None:
        """Test that a plain float field rejects a dict value."""
        with self.assertRaises(pydantic.ValidationError):
            WoodRangeV1(recycled_content={"min": 0.1, "max": 0.5})  # type: ignore[arg-type]

    def test_float_field_accepts_float(self) -> None:
        """Test that a plain float field accepts a float value."""
        model = WoodRangeV1(recycled_content=0.5)
        self.assertEqual(model.recycled_content, 0.5)

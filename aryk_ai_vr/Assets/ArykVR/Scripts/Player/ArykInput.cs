using System;
using UnityEngine;
using UnityEngine.InputSystem;

namespace ArykVR.Player
{
    /// <summary>
    /// Все действия ввода, заданные кодом. Привязки по usage ({Primary2DAxis}, {TriggerButton}…) работают с любым
    /// OpenXR-профилем, включая Windows Mixed Reality через SteamVR (Oasis): стик, тачпад, курок, грип, меню.
    /// В скобках — клавиатура/мышь для режима без очков.
    /// </summary>
    public class ArykInput : IDisposable
    {
        public readonly InputAction Move;          // левый стик (WASD) — полёт
        public readonly InputAction RightStick;    // правый стик: X — поворот, Y — вверх/вниз
        public readonly InputAction KeyVertical;   // (Q/E, Ctrl/Space)
        public readonly InputAction KeyTurn;       // (←/→)
        public readonly InputAction Boost;         // левый грип (Shift) — ускорение ×3
        public readonly InputAction Grab;          // правый грип (колесо мыши нажато) — «тянуть карту»
        public readonly InputAction Select;        // правый курок (ЛКМ) — выбрать
        public readonly InputAction FlyTrigger;    // левый курок — лететь туда, куда указывает левый контроллер
        public readonly InputAction Menu;          // кнопка меню (Tab) — показать/скрыть меню
        public readonly InputAction NextCritical;  // нажатие правого стика (F) — к следующему критическому
        public readonly InputAction Overview;      // нажатие левого стика (O) — обзор города сверху
        public readonly InputAction ClosePanel;    // правый тачпад (Esc) — закрыть карточку
        public readonly InputAction Look;          // (мышь)
        public readonly InputAction LookHold;      // (ПКМ)
        public readonly InputAction ToggleNight;   // (N)
        public readonly InputAction Tour;          // (T)

        public ArykInput()
        {
            Move = new InputAction("Move", InputActionType.Value, expectedControlType: "Vector2");
            Move.AddBinding("<XRController>{LeftHand}/{Primary2DAxis}");
            Move.AddCompositeBinding("2DVector")
                .With("Up", "<Keyboard>/w").With("Down", "<Keyboard>/s")
                .With("Left", "<Keyboard>/a").With("Right", "<Keyboard>/d");

            RightStick = new InputAction("RightStick", InputActionType.Value, expectedControlType: "Vector2");
            RightStick.AddBinding("<XRController>{RightHand}/{Primary2DAxis}");

            KeyVertical = new InputAction("KeyVertical", InputActionType.Value, expectedControlType: "Axis");
            KeyVertical.AddCompositeBinding("1DAxis").With("Negative", "<Keyboard>/q").With("Positive", "<Keyboard>/e");
            KeyVertical.AddCompositeBinding("1DAxis").With("Negative", "<Keyboard>/leftCtrl").With("Positive", "<Keyboard>/space");

            KeyTurn = new InputAction("KeyTurn", InputActionType.Value, expectedControlType: "Axis");
            KeyTurn.AddCompositeBinding("1DAxis").With("Negative", "<Keyboard>/leftArrow").With("Positive", "<Keyboard>/rightArrow");

            Boost = Button("Boost", "<XRController>{LeftHand}/{GripButton}", "<Keyboard>/leftShift");
            Grab = Button("Grab", "<XRController>{RightHand}/{GripButton}", "<Mouse>/middleButton");
            Select = Button("Select", "<XRController>{RightHand}/{TriggerButton}", "<Mouse>/leftButton");
            FlyTrigger = new InputAction("FlyTrigger", InputActionType.Value, expectedControlType: "Axis");
            FlyTrigger.AddBinding("<XRController>{LeftHand}/{Trigger}");
            Menu = Button("Menu", "<XRController>{LeftHand}/{MenuButton}", "<XRController>{RightHand}/{MenuButton}", "<Keyboard>/tab");
            NextCritical = Button("NextCritical", "<XRController>{RightHand}/{Primary2DAxisClick}", "<Keyboard>/f");
            Overview = Button("Overview", "<XRController>{LeftHand}/{Primary2DAxisClick}", "<Keyboard>/o");
            ClosePanel = Button("ClosePanel", "<XRController>{RightHand}/{Secondary2DAxisClick}", "<Keyboard>/escape");
            Look = new InputAction("Look", InputActionType.Value, "<Mouse>/delta", expectedControlType: "Vector2");
            LookHold = Button("LookHold", "<Mouse>/rightButton");
            ToggleNight = Button("ToggleNight", "<Keyboard>/n");
            Tour = Button("Tour", "<Keyboard>/t");

            foreach (var a in All()) a.Enable();
        }

        static InputAction Button(string name, params string[] bindings)
        {
            var a = new InputAction(name, InputActionType.Button);
            foreach (var b in bindings) a.AddBinding(b);
            return a;
        }

        InputAction[] All() => new[]
        {
            Move, RightStick, KeyVertical, KeyTurn, Boost, Grab, Select, FlyTrigger, Menu, NextCritical, Overview, ClosePanel, Look, LookHold,
            ToggleNight, Tour,
        };

        public void Dispose()
        {
            foreach (var a in All())
            {
                a.Disable();
                a.Dispose();
            }
        }
    }
}

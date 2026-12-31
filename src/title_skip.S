/* Interior-branch detour for the title screen (state 0x10).
 *
 * Original two instructions at main+0x67BBEC (runtime 0x87BBEC):
 *   0087bbec  tst r5, r6
 *   0087bbf0  beq 0x87d384      (no Confirm -> title timer / idle path)
 *   0087bbf4  confirm path      (state 0x10 -> 0x11 and GUI setup)
 *
 * Forge's interior hook replaces exactly these two words with a jump to this
 * function. The caller's SP, LR and all non-r12 registers are left untouched.
 * r12 is caller-saved and not live across the input branch.
 *
 * This is a naked tail-jump routine: it never returns, it jumps back into the
 * title update. That preserves the title handler's original stack frame.
 *
 * Addresses of the C globals are loaded with the compiler's PIC pattern
 * (literal = symbol - (pc_instruction + 8)), so no text relocations are
 * emitted.
 */
.syntax unified
.arm
.text
.align 2
.global title_confirm_branch_detour
.type title_confirm_branch_detour,%function
title_confirm_branch_detour:
    ldr r12, .Lflag_off
.Lflag_pc:
    ldr r12, [pc, r12]
    cmp r12, #0
    bne .Lforce_confirm
    tst r5, r6
    bne .Lforce_confirm
    ldr r12, .Lno_confirm_off
.Lno_confirm_pc:
    ldr r12, [pc, r12]
    bx r12
.Lforce_confirm:
    ldr r12, .Lconfirm_off
.Lconfirm_pc:
    ldr r12, [pc, r12]
    bx r12
.size title_confirm_branch_detour, . - title_confirm_branch_detour

.align 2
.Lflag_off:
    .word title_force_confirm_path - (.Lflag_pc + 8)
.Lno_confirm_off:
    .word title_branch_no_confirm_target - (.Lno_confirm_pc + 8)
.Lconfirm_off:
    .word title_branch_confirm_target - (.Lconfirm_pc + 8)

/* Interior-branch detour for the shared state-0x11 main-menu input routine.
 *
 * Original two instructions at main+0x67D44C (runtime 0x87D44C):
 *   0087d44c  cmp r0, #1
 *   0087d450  bne 0x87d7fc      (not a menu confirm -> cursor handling)
 *   0087d454  confirm path      (state = title+0x60d + 0x12; Continue = 0x13)
 *
 * When the plugin's flag is set, select index 1 and take the confirm path
 * without any key. Otherwise reproduce the original cmp/bne exactly.
 */
.text
.align 2
.global title_continue_branch_detour
.type title_continue_branch_detour,%function
title_continue_branch_detour:
    ldr r12, .Lcflag_off
.Lcflag_pc:
    ldr r12, [pc, r12]
    cmp r12, #0
    bne .Lcforce
    cmp r0, #1
    bne .Lcno
.Lcconfirm:
    ldr r12, .Lcconfirm_off
.Lcconfirm_pc:
    ldr r12, [pc, r12]
    bx r12
.Lcforce:
    mov r12, #1
    strb r12, [r4, #0x60d]
    b .Lcconfirm
.Lcno:
    ldr r12, .Lcno_off
.Lcno_pc:
    ldr r12, [pc, r12]
    bx r12
.size title_continue_branch_detour, . - title_continue_branch_detour

.align 2
.Lcflag_off:
    .word title_force_continue_path - (.Lcflag_pc + 8)
.Lcconfirm_off:
    .word title_continue_confirm_target - (.Lcconfirm_pc + 8)
.Lcno_off:
    .word title_continue_no_confirm_target - (.Lcno_pc + 8)

/* Interior-branch detour for the Character Select save-list UI's A test.
 *
 * Original two instructions at main+0x3E2A4C (runtime 0x5E2A4C):
 *   005e2a4c  tst r5, #0x2000
 *   005e2a50  beq 0x5e2c18      (no Confirm -> leave the list update)
 *   005e2a54  confirm path      (valid row -> open the character prompt)
 *
 * When the plugin's flag is set, set the local A bit and take the normal
 * confirm path without changing sFestaPad or any other game state. Otherwise
 * reproduce the original tst/beq exactly. r5 is the local pad word, not live
 * in the caller after this function returns; r12 is caller-saved. */
.text
.align 2
.global charselect_confirm_branch_detour
.type charselect_confirm_branch_detour,%function
charselect_confirm_branch_detour:
    ldr r12, .Lcsflag_off
.Lcsflag_pc:
    ldr r12, [pc, r12]
    cmp r12, #0
    bne .Lcsforce
    tst r5, #0x2000
    bne .Lcsconfirm
    ldr r12, .Lcsno_off
.Lcsno_pc:
    ldr r12, [pc, r12]
    bx r12
.Lcsforce:
    orr r5, r5, #0x2000
.Lcsconfirm:
    ldr r12, .Lcsconfirm_off
.Lcsconfirm_pc:
    ldr r12, [pc, r12]
    bx r12
.size charselect_confirm_branch_detour, . - charselect_confirm_branch_detour

.align 2
.Lcsflag_off:
    .word charselect_force_confirm - (.Lcsflag_pc + 8)
.Lcsconfirm_off:
    .word charselect_confirm_target - (.Lcsconfirm_pc + 8)
.Lcsno_off:
    .word charselect_no_confirm_target - (.Lcsno_pc + 8)

.section .note.GNU-stack,"",%progbits
